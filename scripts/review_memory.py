#!/usr/bin/env python3
import argparse
import contextlib
import copy
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_watch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER_PREFIX = "review-pr-"
STATE_FILE = "review.json"
COMMENTS_FILE = "comments.locked.json"

USAGE = "\n".join([
    "devflow review-memory: the memory of an impact review (skills/review-pr). Only this script writes the review folder.",
    "",
    "  open      --workspace <ws> (--pr <n|url> | --range <base..head>) [--repo <dir>] [--issue-file <json>] [--kinds a,b]",
    "  classify  --workspace <ws> --pr <key> --input <json|->  [{item, kind: claim|decision|context} | {item, split: [text, ...]}]",
    "  record    ...  --input <json|->                         one batch, every key optional: {facts, searches, reproductions, checks,",
    "                                                          compares, answers, points, before, path, kinds}; all or nothing",
    "  pending | show                                         what is missing | everything, with groups and verdict",
    "  comments                                               release the comments of other reviewers (after the questions)",
    "  close                                                  refused with pending; else verdict, page and record",
    "  resume                                                 bind the open review to this session (another chat, after a restart)",
    "  abandon                                                release the hooks of a review left behind (the files stay)",
    "",
    "Every command has its own --help with the input format, the accepted values and an example (`record --help` has them all).",
    "Text always comes as JSON, never from arguments: a file, or stdin with `--input -` and a quoted heredoc (<<'EOF').",
])

L = lambda en, pt: {"en": en, "pt-BR": pt}

PR_REVIEW = {
    "sources": {
        "pr": L("PR", "PR"),
        "issue": L("Issue", "Issue"),
        "issue-comment": L("Issue comment", "Comentário da Issue"),
    },
    "default_sets": ("core",),
    "drop_lines": (
        re.compile(r"^\s*\[[^\]]+\]:\s*<?(?:[a-z][a-z0-9+.-]*://|mailto:|www\.)\S*?>?"
                   r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*$", re.I),
        re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$"),
    ),
    "footer_lines": (
        re.compile(r"^\s*(?:[^\w\s]\s*)?Generated with \[[^\]]+\]\([^)\s]+\)\.?\s*$", re.I),
        re.compile(r"^\s*Co-Authored-By:\s*[^<]*<[^>@\s]+@[^>\s]+>\s*$", re.I),
    ),
    "titles": {"pr": "PR title", "issue": "Issue title"},
    "bot_logins": re.compile(r"(\[bot\]|[-_]bot)$", re.I),
    "question_sets": {
        "core": [
            ("path", L("The full path, from entry to exit, including the neighbouring system",
                       "O caminho completo, da entrada à saída, incluindo o sistema vizinho")),
            ("entries", L("Every entry point that reaches the changed code", "Todas as entradas que chegam ao código alterado")),
            ("callers", L("What changes for callers and consumers, before and after", "O que muda para quem chama e para quem consome, antes e depois")),
            ("occurrence", L("One real occurrence followed end to end", "Uma ocorrência real seguida de ponta a ponta")),
            ("proof", L("The proof: would each new or changed test fail without the change?", "A prova: cada teste novo ou alterado falharia sem a mudança?")),
            ("rollback", L("Going back: can it be reverted, and does the data written while it was live go back too?",
                           "Dá para voltar atrás, e os dados gravados enquanto ela esteve no ar voltam junto?")),
        ],
        "flow": [
            ("budget", L("Where it runs and the time budget: transaction, lock, loop, batch, calls times timeout",
                         "Onde roda e o orçamento de tempo: transação, lock, laço, lote, chamadas vezes timeout")),
            ("middle", L("Failure in the middle: the state of each system, and what the next attempt does",
                         "Falha no meio: o estado de cada sistema e o que a próxima tentativa faz")),
            ("down", L("Each dependency down: does the code block or let through?", "Cada dependência fora do ar: o código trava ou deixa passar?")),
            ("environment", L("Facts of the environment: versions, indexes, settings, timeouts, volume", "Fatos do ambiente: versões, índices, configurações, timeouts, volume")),
            ("signal", L("Signal in production: what would show the change is wrong?", "Sinal em produção: o que mostraria que a mudança está errada?")),
        ],
        "screen": [
            ("actions", L("Every action of the old screen and where it is on the new one", "Toda ação da tela antiga e onde ela está na nova")),
            ("errors", L("The exact text of each error, before and after", "O texto exato de cada erro, antes e depois")),
            ("inflight", L("What the user can do while the request is in flight", "O que o usuário pode fazer enquanto a requisição está em andamento")),
            ("stubs", L("Which component the tests replace with a stub", "Qual componente os testes trocam por um stub")),
            ("opened", L("Was the screen opened and used?", "A tela foi aberta e usada?")),
        ],
        "refactor": [
            ("characterization", L("Was the characterization written before any behavior change?", "A caracterização foi escrita antes de qualquer mudança de comportamento?")),
            ("mixed", L("Did a rule change come in the same pull request?", "Veio uma mudança de regra no mesmo pull request?")),
            ("undocumented", L("Callers that relied on an undocumented behavior", "Quem chama e dependia de um comportamento não documentado")),
        ],
        "rule": [
            ("values", L("The possible values of each stored field, counted: what does the new rule do with each?",
                         "Os valores possíveis de cada campo já gravado, contados: o que a nova regra faz com cada um?")),
            ("written", L("Is the decision written where a reviewer can read it?", "A decisão está escrita onde um revisor pode ler?")),
        ],
    },
}

KINDS = ("claim", "decision", "context")
CHECK_RESULTS = ("holds", "diverges", "unverifiable")
ORIGINS = ("seen", "code", "deduced", "unverified")
STRENGTH = {"unverified": 0, "deduced": 1, "code": 2, "seen": 3}
WEAK = ("unverified", "deduced")
CATEGORIES = ("not-solved", "wrong-result", "lost-data", "leak", "broken-consumer", "unrepaired-state", "outside-list", "unrelated")
RELATIONS = ("causes", "worsens", "preexisting")
STATUSES = ("answered", "not-applicable", "not-looked")
REPRODUCE = ("reproduced", "not-reproduced", "not-possible")
FIVE = ("case", "weak_point", "if_nothing", "ask")
POINT_FIELDS = ("point", "title", "category", "relation", "claim", "links", "two_readings", "readings", "exits", "note", "drop",
                "reopens", "new_fact") + FIVE
REPRODUCE_ON = ("system", "imitation")
BEFORE_FIELDS = ("problem", "mechanism", "how_to_tell", "declared", "issue_vs_pr")
PLAIN_FIELDS = ("pr", "verdict")
READ_ONLY = ("pending", "show")
FACT_FIELDS = ("fact", "ref", "text", "origin", "evidence", "journal", "absence", "tried", "blocked_by", "stopped_at")
UNVERIFIED_FIELDS = ("tried", "blocked_by", "stopped_at")
STOPPED_AT = ("search", "reproduce")
SEARCH_FIELDS = ("fact", "where", "period", "result", "impossible", "journal", "complete", "left_out")
DROP_REASONS = ("refuted", "duplicate", "no-concrete-case")
DROP_FIELDS = {"refuted": ("reason", "facts"), "duplicate": ("reason", "point"), "no-concrete-case": ("reason", "tried")}
LOCATION = re.compile(r"\S+:\d+")
SKIPPED = ("not-looked", "unverifiable", "not-checked", "no-concrete-case", "unverified", "search-impossible", "not-reproducible")
WEIGHT = {"fix": 2, "test": 1}
REPRODUCTION_FIELDS = ("fact", "result", "on", "text", "journal")
CHECK_FIELDS = ("item", "result", "origin", "journal", "evidence", "facts", "no_point_reason")
CHECK_ORIGINS = ("code", "seen")
POINT_CLAIM_RESULTS = ("diverges", "unverifiable")
PROMISE_WORDS = {"en": ("will", "won't"), "pt-BR": ("vai", "vão", "irá", "irão")}
PROMISE = re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for words in PROMISE_WORDS.values() for w in words) + r")(?!\w)", re.I)
COMPARE_FIELDS = ("item", "author_list", "code_list", "rests_on")
CODE_ENTRY_FIELDS = ("text", "matches")
ANSWER_FIELDS = ("question", "status", "answer", "reason", "tried", "blocked_by", "not_checked")
LINK_FIELDS = ("fact", "depends")
EXIT_FIELDS = ("code", "statement")
PATH_FIELDS = ("steps", "consumers")
STEP_FIELDS = ("name", "note", "mark")
CONSUMER_FIELDS = ("who", "what", "mentioned")
KINDS_FIELDS = ("add", "none")
CLASSIFY_FIELDS = ("item", "kind", "split")
LOCK_WAIT, LOCK_STALE = 10.0, 30.0

WORDS = {
    "en": {
        "files": ("review.html", "review.md"), "page_title": "Impact review", "no_issue": "no Issue",
        "verdicts": {"can-go-up": "Can go up", "after-tests": "Can go up after the tests", "needs-fixing": "Needs fixing"},
        "verdict_class": {"can-go-up": "ok", "after-tests": "test", "needs-fixing": "fix"},
        "summary": "Points to fix before merging: {fix}. Points to test first: {test}.",
        "skipped": " Not looked at or not checked: {count}.",
        "lead": "Commit reviewed {commit}, base branch {base}.",
        "fix": "Fix before merging", "test": "Test before merging", "suggestion": "Suggestions, the author decides",
        "decisions": "Author's decisions", "checked": "Checked and fine", "proof": "Proof we ask the author for",
        "path": "The path of the change", "consumers": "Who else reaches the changed code, and who consumes what it produces",
        "already": "Already like this before this PR", "outside": "Outside this PR", "notlooked": "Not looked at",
        "nothing_left": "Nothing was left out.",
        "what": "What happens", "states": "What the PR states", "readings": "Two readings of the statement", "comes": "Where this comes from",
        "weak": "Weak point", "ifnot": "If nothing is done", "ask": "What we ask", "exit_code": "Fix the code", "exit_statement": "Or change the statement of the PR",
        "origins": {"seen": "We saw it happen", "code": "It is in the code", "deduced": "It is a deduction", "unverified": "We could not check"},
        "not_decisive": "the conclusion does not depend on it", "searched": "Looked in {where}, {period}: {count} found",
        "repro": {"reproduced": "Reproduced", "not-reproduced": "Tried to reproduce, it did not happen", "not-possible": "Not reproduced"},
        "rests_on": "Rests on", "only_author": "Listed by the author, not done by the code", "matches": "Matches the code",
        "mentioned": "the PR mentions it", "not_mentioned": "the PR does not mention it", "tag_pr": "the PR changes it", "tag_fail": "where it fails",
        "tried": "Tried", "blocked": "What stopped it", "unverifiable": "Could not be checked", "need_proof": "Proof asked",
        "footer": "Sources: code, logs, data and CI, read only. Nothing was published to the PR.",
        "record_points": "Points", "record_skipped": "Not looked at", "closes": "what closes it",
        "before": "Before the diff", "before_labels": {"problem": "The problem", "mechanism": "The mechanism that causes it",
                                                      "how_to_tell": "How to tell it is solved", "declared": "What the PR declares",
                                                      "issue_vs_pr": "The Issue against the PR"},
        "repro_imitation": "Reproduced on an imitation, not on the real system", "repro_system": "on the real system",
        "searched_impossible": "Could not look in {where}, {period}: {reason}", "from_decision": "from the decision",
        "diverges_title": "Where the statement diverges and it is not a point", "diverges_reason": "Why it is not a point",
        "complete": "everything in that place and period was searched", "left_out": "left out: {what}",
        "stopped_at": "Stopped at", "stopped": {"search": "the search", "reproduce": "the reproduction"},
        "dropped": "Dropped", "record_dropped": "Dropped",
        "drop_reasons": {"refuted": "Refuted", "duplicate": "Duplicate of", "no-concrete-case": "No concrete case found"},
        "drop_attempt": "Drop attempted ({reason}), not accepted: the proof is not strong enough to take the point out",
        "answers": "The author has three valid answers to each point above, and any of them closes it: fix it; show it does not "
                   "happen (run the test asked, or bring a fact that defeats the reasoning); accept the risk in writing on the pull "
                   "request. Silence closes nothing.",
        "unused": "Facts recorded that no conclusion cites: {facts}",
        "short": "In a few words", "short_labels": {"pr": "What the PR does", "verdict": "The verdict"},
        "see_proof": "See the proof", "action": "What needs action before merging", "details": "Details", "open_pr": "Open the pull request",
    },
    "pt-BR": {
        "files": ("revisao.html", "revisao.md"), "page_title": "Revisão de impacto", "no_issue": "sem Issue",
        "verdicts": {"can-go-up": "Pode subir", "after-tests": "Pode subir depois dos testes", "needs-fixing": "Precisa corrigir"},
        "verdict_class": {"can-go-up": "ok", "after-tests": "test", "needs-fixing": "fix"},
        "summary": "Pontos para corrigir antes de subir: {fix}. Pontos para testar antes: {test}.",
        "skipped": " Não olhado ou não conferido: {count}.",
        "lead": "Commit revisado {commit}, branch base {base}.",
        "fix": "Corrigir antes de subir", "test": "Testar antes de subir", "suggestion": "Sugestões, o autor decide",
        "decisions": "Decisões do autor", "checked": "Conferido e certo", "proof": "Prova que pedimos ao autor",
        "path": "O caminho da mudança", "consumers": "Quem mais chega ao código alterado, e quem consome o que ele produz",
        "already": "Já era assim antes deste PR", "outside": "Fora deste PR", "notlooked": "Não olhamos",
        "nothing_left": "Nada ficou de fora.",
        "what": "O que acontece", "states": "O que o PR afirma", "readings": "Duas leituras da afirmação", "comes": "De onde vem",
        "weak": "Ponto fraco", "ifnot": "Se nada for feito", "ask": "O que pedimos", "exit_code": "Corrigir o código", "exit_statement": "Ou ajustar a frase do PR",
        "origins": {"seen": "Vimos acontecer", "code": "Está no código", "deduced": "É uma dedução", "unverified": "Não conseguimos conferir"},
        "not_decisive": "a conclusão não depende dele", "searched": "Procuramos em {where}, {period}: {count} encontrada(s)",
        "repro": {"reproduced": "Reproduzido", "not-reproduced": "Tentamos reproduzir, não aconteceu", "not-possible": "Não reproduzido"},
        "rests_on": "Se apoia em", "only_author": "O autor lista, o código não faz", "matches": "Bate com o código",
        "mentioned": "o PR menciona", "not_mentioned": "o PR não menciona", "tag_pr": "o PR muda", "tag_fail": "onde falha",
        "tried": "O que tentamos", "blocked": "O que impediu", "unverifiable": "Não deu para conferir", "need_proof": "Prova pedida",
        "footer": "Fontes: código, logs, dados e CI, só leitura. Nada foi publicado no PR.",
        "record_points": "Pontos", "record_skipped": "Não olhamos", "closes": "o que fecha",
        "before": "Antes do diff", "before_labels": {"problem": "O problema", "mechanism": "O mecanismo que o causa",
                                                     "how_to_tell": "Como saber que foi resolvido", "declared": "O que o PR declara",
                                                     "issue_vs_pr": "A Issue contra o PR"},
        "repro_imitation": "Reproduzido numa imitação, não no sistema real", "repro_system": "no sistema real",
        "searched_impossible": "Não deu para procurar em {where}, {period}: {reason}", "from_decision": "da decisão",
        "diverges_title": "Onde a afirmação diverge e não é um ponto", "diverges_reason": "Por que não é um ponto",
        "complete": "procuramos em tudo naquele lugar e período", "left_out": "ficou de fora: {what}",
        "stopped_at": "Parou em", "stopped": {"search": "a busca", "reproduce": "a reprodução"},
        "dropped": "Descartados", "record_dropped": "Descartados",
        "drop_reasons": {"refuted": "Refutado", "duplicate": "Repete o ponto", "no-concrete-case": "Sem caso concreto"},
        "drop_attempt": "Tentativa de descarte ({reason}) não aceita: a prova não é forte o bastante para tirar o ponto",
        "answers": "O autor tem três respostas válidas para cada ponto acima, e qualquer uma delas fecha o ponto: corrigir; mostrar "
                   "que não acontece (rodar o teste pedido, ou trazer um fato que derruba o raciocínio); aceitar o risco por escrito "
                   "no pull request. Silêncio não fecha nada.",
        "unused": "Fatos gravados que nenhuma conclusão cita: {facts}",
        "short": "Em poucas palavras", "short_labels": {"pr": "O que o PR faz", "verdict": "O veredito"},
        "see_proof": "Ver a prova", "action": "O que precisa de ação antes de subir", "details": "Detalhes", "open_pr": "Abrir o pull request",
    },
}
CHIP = {"seen": "seen", "code": "code", "deduced": "deduced", "unverified": "unchecked"}


class Refusal(Exception):
    pass


def fail(message):
    raise Refusal(message)


def allowed(data, fields, what):
    unknown = [key for key in data if key not in fields]
    if unknown:
        fail(f"unknown field(s) {unknown}: {what} takes {list(fields)}")


def today():
    return datetime.date.today().isoformat()


def config():
    path = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        fail("devflow is not set up (run /devflow:setup)")


def find_workspace(value, cfg):
    if os.path.isdir(value):
        return value
    vault = cfg.get("vault")
    if vault and os.path.isdir(os.path.join(vault, "issues", value)):
        return os.path.join(vault, "issues", value)
    fail(f"workspace not found: {value}")


def read_input(path):
    if not path:
        fail("this command needs --input <json file> (or --input - to read stdin)")
    where = "stdin" if path == "-" else path
    try:
        if path == "-":
            return json.loads(sys.stdin.read().lstrip("﻿"))
        with open(path, encoding="utf-8-sig") as handle:
            return json.load(handle)
    except OSError as error:
        fail(f"cannot read {where}: {error}")
    except ValueError as error:
        fail(f"invalid JSON in {where}: {error}")


def load_input(path):
    data = read_input(path)
    items = data if isinstance(data, list) else [data]
    if not items or not all(isinstance(entry, dict) for entry in items):
        fail("the input must be a JSON object, or a non-empty list of objects")
    return items


def text_of(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        fail(f"'{key}' must be a non-empty string")
    return value.strip()


def number_of(data, key):
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        fail(f"'{key}' must be a number")
    return value


def choice_of(data, key, allowed):
    value = data.get(key)
    if value not in allowed:
        fail(f"'{key}' must be one of {list(allowed)}")
    return value


def find(entries, number, what):
    for entry in entries:
        if entry["id"] == number:
            return entry
    fail(f"no {what} {number}")


def run(command, cwd=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", cwd=cwd)
    except OSError as error:
        fail(f"cannot run {command[0]}: {error}")
    return done


def short(text, size=140):
    text = " ".join(text.split())
    return text if len(text) <= size else text[:size - 1] + "…"


def normal(text):
    return re.sub(r"[\s.;,]+$", "", re.sub(r"\s+", " ", text.strip().casefold()))


BULLET = re.compile(r"^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$")


FENCE = re.compile(r"^\s*```")


HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s+(.*?))?\s*$")


def dropped(line):
    return any(rule.match(line) for rule in PR_REVIEW["drop_lines"])


def footer_start(lines):
    at = len(lines)
    while at > 0 and (not lines[at - 1].strip() or dropped(lines[at - 1])
                      or any(rule.match(lines[at - 1]) for rule in PR_REVIEW["footer_lines"])):
        at -= 1
    return at


def opens_item(bullet, current, ordered):
    return bullet.group(1) is None or current is None or bullet.group(1) == "1" or ordered


def paragraph_items(lines):
    pieces, current, ordered = [], None, False
    for line in lines:
        bullet = BULLET.match(line)
        if bullet and opens_item(bullet, current, ordered):
            current = [bullet.group(2).strip()]
            ordered = bullet.group(1) is not None
            pieces.append(current)
        elif current is None:
            current = [line.strip()]
            pieces.append(current)
        else:
            current.append(line.strip())
    return [" ".join(piece).strip() for piece in pieces]


def code_block(lines, at):
    indent = len(lines[at]) - len(lines[at].lstrip())
    block, at = [lines[at][indent:].rstrip()], at + 1
    while at < len(lines):
        block.append(lines[at][indent:].rstrip() if lines[at][:indent].strip() == "" else lines[at].rstrip())
        if FENCE.match(lines[at]):
            return "\n".join(block), at + 1
        at += 1
    return "\n".join(block), at


def split_items(text):
    text = re.sub(r"<!--.*?-->", "", (text or "").replace("\r\n", "\n"), flags=re.S)
    found, block, state = [], [], {"section": None, "heading": None, "mark": 0}

    def flush():
        lines = list(block)
        block.clear()
        for body in paragraph_items(lines) if lines else []:
            if body:
                found.append({"text": body, "section": state["section"]})

    def bare_heading():
        if state["heading"] and len(found) == state["mark"]:
            found.append({"text": state["heading"][0], "section": state["heading"][1]})

    lines = text.split("\n")
    lines, at = lines[:footer_start(lines)], 0
    while at < len(lines):
        line = lines[at]
        if FENCE.match(line):
            flush()
            code, at = code_block(lines, at)
            if len(found) > state["mark"]:
                found[-1]["text"] += "\n" + code
            else:
                found.append({"text": code, "section": state["section"]})
            continue
        heading = HEADING.match(line)
        if heading:
            flush()
            bare_heading()
            title = (heading.group(1) or "").rstrip("#").strip()
            state["heading"] = (title, state["section"]) if title else None
            state["section"], state["mark"] = title or state["section"], len(found)
        elif not line.strip():
            flush()
        elif not dropped(line):
            block.append(line)
        at += 1
    flush()
    bare_heading()
    return found


def json_stream(text):
    decoder, at, found = json.JSONDecoder(), 0, []
    text = text.strip()
    while at < len(text):
        value, end = decoder.raw_decode(text, at)
        found.extend(value if isinstance(value, list) else [value])
        at = end
        while at < len(text) and text[at].isspace():
            at += 1
    return found


def login(entry):
    who = entry.get("author") or entry.get("user") or {}
    return who.get("login", "") if isinstance(who, dict) else str(who)


def is_bot(entry):
    who = entry.get("author") or entry.get("user") or {}
    if isinstance(who, dict) and (who.get("is_bot") or who.get("isBot") or who.get("type") == "Bot"):
        return True
    return bool(PR_REVIEW["bot_logins"].search(login(entry)))


PR_LINK = re.compile(r"^\s*https?://([^/\s]+)/([^/\s]+)/([^/\s]+)/pull/(\d+)")


def pr_number(value):
    match = PR_LINK.match(value) or re.fullmatch(r"\s*(\d+)\s*", value)
    if not match:
        fail(f"--pr must be a number or a pull request link: {value}")
    return int(match.group(match.lastindex))


def pr_repository(url):
    match = PR_LINK.match(url or "")
    if not match:
        return None
    host = match.group(1).lower()
    return ("github.com" if host == "www.github.com" else host, match.group(2).lower(), match.group(3).lower())


def collect_pr(value, repo):
    number = pr_number(value)
    link = PR_LINK.match(value)
    target, api, hostname = [], f"repos/{{owner}}/{{repo}}/pulls/{number}/comments", []
    if link:
        host, owner, name = link.group(1).lower(), link.group(2), link.group(3)
        host = "github.com" if host == "www.github.com" else host
        target = ["-R", f"{owner}/{name}" if host == "github.com" else f"{host}/{owner}/{name}"]
        api = f"repos/{owner}/{name}/pulls/{number}/comments"
        hostname = [] if host == "github.com" else ["--hostname", host]
    fields = "title,body,url,baseRefName,headRefName,headRefOid,commits,statusCheckRollup,reviews,comments,author"
    done = run(["gh", *target, "pr", "view", str(number), "--json", fields], cwd=repo)
    if done.returncode != 0:
        fail(f"gh pr view failed: {done.stderr.strip() or done.stdout.strip()}")
    try:
        data = json.loads(done.stdout)
    except ValueError:
        fail("gh pr view did not return JSON")
    match = PR_LINK.match(data.get("url") or "")
    locked = [{"author": login(c), "bot": is_bot(c), "where": "comment", "body": c.get("body", "")}
              for c in data.get("comments") or [] if c.get("body")]
    locked += [{"author": login(r), "bot": is_bot(r), "where": f"review ({r.get('state', '')})", "body": r.get("body", "")}
               for r in data.get("reviews") or [] if r.get("body")]
    inline = run(["gh", "api", *hostname, api, "--paginate"], cwd=repo)
    if inline.returncode == 0:
        try:
            locked += [{"author": login(c), "bot": is_bot(c), "where": f"{c.get('path', '')}:{c.get('line') or c.get('original_line') or ''}",
                        "body": c.get("body", "")} for c in json_stream(inline.stdout) if c.get("body")]
        except ValueError:
            print("warning: the inline comments could not be read", file=sys.stderr)
    else:
        print("warning: the inline comments could not be fetched", file=sys.stderr)
    pr = {
        "number": number, "title": data.get("title", ""), "url": data.get("url"), "base": data.get("baseRefName"),
        "head": data.get("headRefName"), "commit": data.get("headRefOid"), "author": login(data),
        "repository": match.group(3) if match else os.path.basename(os.path.abspath(repo or ".")),
        "commits": [{"sha": c.get("oid", ""), "message": c.get("messageHeadline", "")} for c in data.get("commits") or []],
        "checks": [{"name": c.get("name") or c.get("context") or "", "state": c.get("conclusion") or c.get("state") or c.get("status") or ""}
                   for c in data.get("statusCheckRollup") or []],
        "approvals": [{"author": login(r), "state": r["state"]} for r in data.get("reviews") or [] if r.get("state") == "APPROVED"],
    }
    pieces = [("pr", item, "") for item in split_items(data.get("body") or "")]
    return str(number), pr, pieces, locked


def collect_range(value, repo):
    if ".." not in value:
        fail("--range must look like base..head")
    base, head = value.split("..", 1)
    if not base.strip() or not head.strip() or head.startswith("."):
        fail(f"--range must look like base..head, with both sides: {value}")
    top = run(["git", "rev-parse", "--show-toplevel"], cwd=repo)
    if top.returncode != 0:
        fail(f"--range needs a git repository: {os.path.abspath(repo or '.')} is not one (give it with --repo <dir>)")
    for side, ref in (("base", base), ("head", head)):
        if run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=repo).returncode != 0:
            fail(f"the {side} of --range, {ref!r}, is not a commit, branch or tag of {top.stdout.strip()} "
                 "(fetch it, or fix the name)")
    sha = run(["git", "rev-parse", f"{head}^{{commit}}"], cwd=repo).stdout.strip()
    log = run(["git", "log", "--format=%H%x09%s", value], cwd=repo)
    if log.returncode != 0:
        fail(f"git log {value} failed: {log.stderr.strip()}")
    if not log.stdout.strip():
        fail(f"no commits in {value}: {head} has nothing that {base} lacks (check the order: base..head)")
    pr = {"number": None, "title": value, "url": None, "base": base, "head": head, "commit": sha, "author": "",
          "repository": os.path.basename(top.stdout.strip()) if top.returncode == 0 else "",
          "commits": [{"sha": line.split("\t")[0], "message": line.split("\t", 1)[1] if "\t" in line else ""}
                      for line in log.stdout.splitlines() if line.strip()],
          "checks": [], "approvals": []}
    return f"range-{sha[:7]}", pr, [], []


def collect_issue(path):
    if not path:
        return None, []
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        fail(f"cannot read the Issue file {path}: {error}")
    shape = ("{key, title, description, comments: [{author, body}]}, with title, description and each body as text "
             "(markdown or plain)")
    if not isinstance(data, dict):
        fail(f"the Issue file must be a JSON object {shape}")
    comments = data.get("comments") or []
    wrong = [key for key in ("key", "title", "description") if not isinstance(data.get(key) or "", str)]
    if not isinstance(comments, list) or not all(isinstance(c, dict) for c in comments):
        wrong.append("comments")
    else:
        wrong += [f"comments[{n}].body" for n, c in enumerate(comments) if not isinstance(c.get("body") or "", str)]
    if wrong:
        fail(f"the Issue file {path} has {', '.join(wrong)} in a format that is not text (a tracker document, such as "
             f"Jira's ADF, must be converted to text first): the file takes {shape}")
    pieces = [("issue", item, "") for item in split_items(data.get("description") or "")]
    for comment in comments:
        pieces += [("issue-comment", item, str(comment.get("author") or "")) for item in split_items(comment.get("body") or "")]
    return {"key": data.get("key"), "title": data.get("title") or ""}, pieces


def question_entries(state, sets, start):
    entries = []
    for name in sets:
        for key, _ in PR_REVIEW["question_sets"][name]:
            entries.append({"id": start + len(entries), "set": name, "key": key, "status": None, "answer": None,
                            "reason": None, "tried": None, "blocked_by": None, "not_checked": []})
    return entries


def question_text(question, language):
    for key, text in PR_REVIEW["question_sets"][question["set"]]:
        if key == question["key"]:
            return text.get(language) or text["en"]
    return question["key"]


def parse_sets(value):
    names = [name.strip() for name in (value or "").split(",") if name.strip()]
    extra = [name for name in PR_REVIEW["question_sets"] if name not in PR_REVIEW["default_sets"]]
    unknown = [name for name in names if name not in extra]
    if unknown:
        fail(f"unknown kind(s) {unknown}: choose from {extra}")
    return names


STATE_KEYS = ("closed", "pr", "items", "questions", "facts", "points", "comments")


def read_state(path):
    restore = (f"restore it from a copy (the Vault's history or a backup); to start over instead, the user removes the folder "
               f"{os.path.dirname(path)} and the review is opened again")
    try:
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
    except OSError as error:
        fail(f"cannot read the review file {path}: {error}")
    except ValueError as error:
        fail(f"the review file {path} is not valid JSON ({error}): {restore}")
    missing = [key for key in STATE_KEYS if key not in state] if isinstance(state, dict) else list(STATE_KEYS)
    if missing:
        fail(f"the review file {path} is not a review (it lacks {missing}): {restore}")
    return state


class Review:
    def __init__(self, args):
        cfg = config()
        self.language = cfg.get("language") or "en"
        self.words = WORDS.get(self.language, WORDS["en"])
        self.workspace = find_workspace(args.workspace, cfg)
        self.key = getattr(args, "pr", None)
        self.state = None

    @property
    def folder(self):
        return os.path.join(self.workspace, FOLDER_PREFIX + str(self.key))

    @property
    def path(self):
        return os.path.join(self.folder, STATE_FILE)

    def load(self, allow_closed):
        if not self.key:
            fail("--pr <key> is required")
        if not os.path.exists(self.path):
            fail(f"no review open for {self.key}: run `open` first")
        self.state = read_state(self.path)
        if self.state["closed"] and not allow_closed:
            fail("the review is closed: a second round is a separate step")
        return self.state

    @contextlib.contextmanager
    def writing(self):
        if not self.key:
            fail("--pr <key> is required")
        if not os.path.isdir(self.folder):
            fail(f"no review open for {self.key}: run `open` first")
        lock = self.path + ".lock"
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(lock) > LOCK_STALE:
                        os.remove(lock)
                        continue
                except OSError:
                    continue
                if time.time() > deadline:
                    fail(f"the review is busy: another command holds {lock} (remove it only if no command is running)")
                time.sleep(0.02)
        try:
            yield
        finally:
            try:
                os.remove(lock)
            except OSError:
                pass

    def save(self):
        write_json(self.path, self.state)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def pr_key(review, number, pr):
    mine = pr_repository(pr["url"])
    candidates = [number]
    if mine:
        candidates += [f"{mine[2]}-{number}", f"{mine[1]}-{mine[2]}-{number}"]
    for key in candidates:
        review.key = key
        if not os.path.exists(review.path):
            return key
        theirs = pr_repository(read_state(review.path)["pr"].get("url"))
        if not mine or not theirs or theirs == mine:
            fail(f"the review of {pr['url'] or number} is already open ({review.path}), under the key {key}")
    fail(f"the review of {pr['url']} cannot get a key: {', '.join(candidates)} are taken by other repositories")


def new_point(number, title, from_item=None):
    return {"id": number, "title": title, "from_item": from_item, "category": None, "relation": None, "claim": None, "links": [],
            "case": None, "weak_point": None, "if_nothing": None, "ask": None, "two_readings": False, "readings": [],
            "exits": {}, "note": None, "drop": None, "reopens": None, "new_fact": None}


def new_item(number, source, author, section, text):
    return {"id": number, "source": source, "author": author or None, "section": section, "text": text,
            "kind": None, "result": None, "origin": None, "journal": [], "facts": [], "evidence": None, "no_point_reason": None,
            "compared": False,
            "author_list": [], "code_list": [], "only_in_author_list": [], "rests_on": None}


def reproductions(fact):
    found = list(fact.get("reproductions") or [])
    if fact.get("reproduced") and not found:
        found.append(fact["reproduced"])
    return found


def depends(state, point):
    return [find(state["facts"], link["fact"], "fact") for link in point["links"] if link["depends"]]


def seal(state, point):
    facts = depends(state, point)
    return min((f["origin"] for f in facts), key=lambda o: STRENGTH[o]) if facts else None


def contradictions(fact):
    if not fact.get("absence"):
        return []
    found = ["a search found it" for s in fact["searches"] if (s["result"] or 0) > 0][:1]
    found += ["a reproduction on the system reproduced it" for r in reproductions(fact)
              if r["result"] == "reproduced" and r.get("on") == "system"][:1]
    return found


def contradicted(fact):
    return bool(contradictions(fact))


def absence_strong(fact):
    if contradicted(fact):
        return False
    if any(r["result"] == "reproduced" and r.get("on") == "imitation" for r in reproductions(fact)):
        return False
    return any(s["result"] == 0 and s.get("complete") for s in fact["searches"]) or \
        any(r["result"] == "not-reproduced" and r.get("on") == "system" for r in reproductions(fact))


def absence_origin(fact):
    return "seen" if absence_strong(fact) else "deduced"


def refutes(fact):
    if any(s.get("left_out") for s in fact["searches"]):
        return False
    if fact.get("absence"):
        return absence_strong(fact)
    if fact["origin"] == "code":
        return bool(LOCATION.search(fact["evidence"]))
    if fact["origin"] == "seen":
        return any(r["result"] == "reproduced" and r.get("on") == "system" for r in reproductions(fact))
    return False


def point_by_id(state, number):
    return next((p for p in state["points"] if p["id"] == number), None)


def duplicate_problem(state, point):
    target = point_by_id(state, point["drop"]["point"])
    if target is None:
        return "which no longer exists"
    seen, current = {point["id"]}, target
    while isinstance(current["drop"], dict) and current["drop"]["reason"] == "duplicate":
        following = current["drop"]["point"]
        if following == point["id"]:
            return "in a cycle of duplicates (each one says it repeats the other)"
        if following in seen:
            break
        seen.add(current["id"])
        current = point_by_id(state, following)
        if current is None:
            break
    if drop_holds(state, target):
        return "which is dropped"
    mine, theirs = grade(state, point), grade(state, target)
    if WEIGHT.get(theirs, 0) < WEIGHT.get(mine, 0):
        return f"which is lighter ({theirs or 'not graded'}, this one is {mine})"
    return None


def drop_holds(state, point):
    drop = point["drop"]
    if not isinstance(drop, dict):
        return False
    if drop["reason"] == "refuted":
        return all(refutes(find(state["facts"], n, "fact")) for n in drop["facts"])
    if drop["reason"] == "duplicate":
        return duplicate_problem(state, point) is None
    return True


def decisive_unverified(state):
    found = {}
    for point in state["points"]:
        if not drop_holds(state, point):
            for fact in depends(state, point):
                if fact["origin"] == "unverified":
                    found[fact["id"]] = fact
    return list(found.values())


def group(state, point):
    return "dropped" if drop_holds(state, point) else grade(state, point)


def grade(state, point):
    category = point["category"]
    if not category:
        return None
    if category == "unrelated":
        return "outside"
    if category == "outside-list":
        return "suggestion"
    if category == "not-solved" and point["claim"] is None:
        return None
    if not point["relation"] or not depends(state, point):
        return None
    if point["relation"] == "preexisting" and point["claim"] is None:
        return "already"
    return "test" if seal(state, point) in WEAK else "fix"


def point_pending(state, point):
    out = []
    number, label = point["id"], f"Point {point['id']}"
    held = drop_holds(state, point)
    drop = point["drop"] if isinstance(point["drop"], dict) else None
    if drop and drop["reason"] == "duplicate" and not held:
        out.append(f"{label}: duplicate of point {drop['point']}, {duplicate_problem(state, point)}: drop it with another "
                   "reason, or undo the drop (drop: null)")
    if drop and drop["reason"] == "refuted":
        for fact in (find(state["facts"], n, "fact") for n in drop["facts"]):
            if contradicted(fact):
                out.append(f"{label}: fact {fact['id']} says it does not happen, but {' and '.join(contradictions(fact))}: "
                           "that contradicts the fact, which cannot support the drop (take it out of drop.facts, or undo the drop)")
    if not held:
        if not point["category"]:
            out.append(f"{label}: category missing (one of {list(CATEGORIES)})")
        elif point["category"] not in ("outside-list", "unrelated"):
            if point["category"] == "not-solved" and point["claim"] is None:
                out.append(f"{label}: the claim of the PR it fails to deliver is missing (claim: the item number)")
            if not point["relation"]:
                out.append(f"{label}: relation to the PR missing (causes, worsens or preexisting)")
            if not depends(state, point):
                out.append(f"{label}: link at least one fact the conclusion depends on (links)")
    if point["reopens"] is not None and point["new_fact"] is None and not held:
        out.append(f"{label} reopens decision {point['reopens']}: record the new fact that defeats the reason the decision rests on "
                   "(new_fact: a fact number)")
    kind = group(state, point)
    if kind in ("suggestion", "outside", "already") and not point["note"]:
        out.append(f"{label}: write the note (what and where, with file:line)")
    detailed = kind in ("fix", "test") or (point["category"] == "not-solved" and point["claim"] is None
                                           and point["relation"] and depends(state, point) and not held)
    if detailed:
        missing = [key for key in FIVE if not point[key]]
        if missing:
            out.append(f"{label}: write the missing items ({', '.join(missing)})")
        if (point["category"] == "not-solved" or point["claim"] is not None) and not (point["exits"].get("code") and point["exits"].get("statement")):
            out.append(f"{label}: offer both exits: fix the code, or change the statement of the PR (exits.code and exits.statement)")
        if point["two_readings"] and len([r for r in point["readings"] if r]) < 2:
            out.append(f"{label}: write both readings of the statement (readings) and ask the author which one holds (ask)")
        for fact in depends(state, point):
            if fact["origin"] != "deduced":
                continue
            where = f"{label}, link fact {fact['id']} (deduced)"
            if not fact["searches"]:
                out.append(f"{where}: look for it already happening and record where (search)")
            elif not reproductions(fact):
                out.append(f"{where}: try to reproduce without writing anything, or say why it cannot be done (reproduce)")
    if not held:
        for fact in depends(state, point):
            if fact["origin"] == "unverified" and not all(fact.get(key) for key in UNVERIFIED_FIELDS):
                out.append(f"{label}, link fact {fact['id']} (unverified): say what was tried (tried), what stopped it (blocked_by) "
                           f"and at which step it stopped (stopped_at: {' | '.join(STOPPED_AT)}), on the fact")
    return out


def where(item):
    return item["source"] + (f", section \"{item['section']}\"" if item.get("section") else "")


def whole(text, indent="    "):
    return "\n".join(indent + line for line in text.split("\n"))


def pending(state, language="en"):
    out = []
    for item in state["items"]:
        text = f"\"{short(item['text'])}\""
        if not item["kind"]:
            out.append(f"Item {item['id']} ({where(item)}): classify it as claim, decision or context.\n{whole(item['text'])}")
        elif item["kind"] == "claim" and not item["result"]:
            out.append(f"Claim {item['id']}: check it against the code and the environment (check), or mark it unverifiable. {text}")
        elif item["kind"] == "claim" and item["result"] == "diverges" and not item["no_point_reason"] \
                and not any(p["claim"] == item["id"] and not drop_holds(state, p) for p in state["points"]):
            out.append(f"Claim {item['id']} diverges: link a point to it (point with claim) or write why it is not a point (no_point_reason). {text}")
        elif item["kind"] == "decision" and not item["compared"]:
            out.append(f"Decision {item['id']}: compare the author's list with what the code does (compare). {text}")
    for question in state["questions"]:
        if not question["status"]:
            out.append(f"Question {question['id']}: {question_text(question, language)}. Answer it, or mark it not-applicable "
                       "(with the reason) or not-looked (with what was tried and what blocked it)")
    for point in state["points"]:
        out += point_pending(state, point)
    if not state.get("before"):
        out.append("Before the diff: record what is known before reading it (before: {problem, mechanism, ...})")
    if not state.get("plain"):
        out.append("In a few words: what the PR does and the verdict, one plain sentence each, for someone who will not read the "
                   "code (plain: {pr, verdict})")
    if not state.get("kinds_choice"):
        out.append("Kinds of change: choose them after reading the PR (kinds: {add: [...]} with the kinds that apply, "
                   "or {none: \"why none of the extra kinds applies\"})")
    comments = state["comments"]
    if comments.get("count") and not comments.get("released"):
        out.append(f"Comments of other reviewers: {comments['count']} locked; release and read them (comments) once every "
                   "question is answered")
    if not out and not checked_entries(state):
        out.append("Checked and fine is empty: record at least one claim that holds (check) or one answered question")
    return out


def cited_facts(state):
    cited = set()
    for point in state["points"]:
        cited.update(link["fact"] for link in point["links"])
        if isinstance(point["drop"], dict) and point["drop"]["reason"] == "refuted":
            cited.update(point["drop"]["facts"])
        if point.get("new_fact") is not None:
            cited.add(point["new_fact"])
    for item in state["items"]:
        cited.update(item.get("facts") or [])
    return cited


def unused_facts(state):
    cited = cited_facts(state)
    return [fact for fact in state["facts"] if fact["id"] not in cited]


def warnings(state):
    out = []
    unused = unused_facts(state)
    if unused:
        out.append("facts cited by nothing (no link, drop, new_fact or check uses them; the page lists them): "
                   + ", ".join(f"fact {fact['id']}" for fact in unused))
    for point in state["points"]:
        if drop_holds(state, point) or seal(state, point) not in WEAK:
            continue
        texts = [point.get(key) or "" for key in ("title", "note") + FIVE]
        words = sorted({match.group(1).casefold() for text in texts for match in PROMISE.finditer(text)})
        if words:
            out.append(f"point {point['id']} rests on a {seal(state, point)} fact but says "
                       + ", ".join(f"'{word}'" for word in words)
                       + ": write what may happen and what would show it, not a promise")
    return out


def checked_entries(state):
    return [i for i in state["items"] if i["kind"] == "claim" and i["result"] == "holds"] + \
           [q for q in state["questions"] if q["status"] == "answered"]


def skipped(state):
    return {"not-looked": sum(1 for q in state["questions"] if q["status"] == "not-looked"),
            "unverifiable": sum(1 for i in state["items"] if i["result"] == "unverifiable"),
            "not-checked": sum(len(q.get("not_checked") or []) for q in state["questions"]),
            "no-concrete-case": sum(1 for p in state["points"] if isinstance(p["drop"], dict)
                                    and p["drop"]["reason"] == "no-concrete-case"),
            "unverified": len(decisive_unverified(state)),
            "search-impossible": sum(1 for f in state["facts"] for s in f["searches"] if s.get("impossible")),
            "not-reproducible": sum(1 for f in state["facts"] for r in reproductions(f) if r["result"] == "not-possible")}


def skipped_text(state):
    counts = skipped(state)
    return " ".join(f"{key}={counts[key]}" for key in SKIPPED)


def verdict(state):
    if pending(state):
        return None
    groups = [group(state, p) for p in state["points"]]
    if "fix" in groups:
        return "needs-fixing"
    return "after-tests" if "test" in groups else "can-go-up"


def session_id():
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def refuse_second_review(review, session):
    pointer = review_watch.find_pointer(session)
    if pointer and os.path.abspath(pointer["folder"]) != os.path.abspath(review.folder):
        other = os.path.basename(pointer["folder"])
        fail(f"this session already watches the review {other} ({pointer['folder']}): close it, or release it with "
             f"`devflow review-memory abandon --workspace {os.path.basename(pointer['workspace'])} --pr {pointer['key']}`, "
             "before another review is bound to this session")
    return pointer


def hooks_line(session, key, workspace):
    if review_watch.valid_session(session):
        return ("hooks: every investigation call of this session (and its subagents) is now recorded in the journal, "
                "and blocked until every item is classified")
    return ("warning: CLAUDE_CODE_SESSION_ID is not set, so no hooks watch this review (no journal, no gate) and no other "
            f"session is touched. From the Claude Code session that does the review, run `devflow review-memory resume "
            f"--workspace {os.path.basename(workspace)} --pr {key}` to bind it")


def cmd_open(args):
    review = Review(args)
    session = session_id()
    refuse_second_review(review, session)
    repo = args.repo
    if args.range:
        key, pr, pieces, locked = collect_range(args.range, repo)
    else:
        if not args.pr:
            fail("open needs --pr <number or link> or --range <base..head>")
        key, pr, pieces, locked = collect_pr(args.pr, repo)
        key = pr_key(review, key, pr)
    review.key = key
    if os.path.exists(review.path):
        read_state(review.path)
        fail(f"the review of {key} is already open ({review.path})")
    issue, issue_pieces = collect_issue(args.issue_file)
    titles = [("pr", {"text": pr["title"].strip(), "section": PR_REVIEW["titles"]["pr"]}, "")] \
        if not args.range and (pr["title"] or "").strip() else []
    if issue and issue["title"].strip():
        titles.append(("issue", {"text": issue["title"].strip(), "section": PR_REVIEW["titles"]["issue"]}, ""))
    items = []
    for source, piece, author in pieces + issue_pieces + titles:
        items.append(new_item(len(items) + 1, source, author, piece["section"], piece["text"]))
    sets = list(PR_REVIEW["default_sets"]) + parse_sets(args.kinds)
    review.state = {"type": "Review", "version": 2, "opened": today(), "round": 1, "closed": False, "pr": pr, "issue": issue,
                    "items": items, "questions": question_entries(None, sets, 1), "facts": [], "points": [], "path": None,
                    "before": None, "comments": {"released": False, "count": len(locked)}, "rounds": []}
    refuse_second_review(review, session)
    review.save()
    write_json(os.path.join(review.folder, COMMENTS_FILE), locked)
    review_watch.activate(review.folder, review.workspace, key, session)
    print(f"review key: {key}")
    print(f"created: {os.path.abspath(review.path)}")
    print(hooks_line(session, key, review.workspace))
    print(f"collected: {len(items)} items, {len(review.state['questions'])} questions, {len(pr['commits'])} commits, "
          f"{len(locked)} comments of other reviewers (locked until the questions are answered)")
    for line in pending(review.state, review.language):
        print(f"- {line}")


class Batch:
    def __init__(self, review, state):
        self.review = review
        self.state = state
        self.refs = {}
        self.lines = []
        self.journal = None

    def known_journal(self):
        if self.journal is None:
            self.journal = {entry["id"] for entry in review_watch.read_journal(self.review.folder)}
        return self.journal

    def fact(self, value):
        if isinstance(value, str):
            if value not in self.refs:
                fail(f"no fact {value!r} in this batch (a ref names a new fact of the same record)")
            return find(self.state["facts"], self.refs[value], "fact")
        if not isinstance(value, int) or isinstance(value, bool):
            fail("'fact' must be a fact number, or the ref of a new fact of the same record")
        return find(self.state["facts"], value, "fact")

    def journal_ids(self, data, required, what):
        value = data.get("journal")
        if value is None and not required:
            return []
        ok = isinstance(value, list) and (value or not required) and all(isinstance(v, int) and not isinstance(v, bool) for v in value)
        if not ok:
            fail(f"{what} needs 'journal': a list with the ids of the journal entries that show it (the hook records every "
                 "investigation call of this session: run the query or the command first)")
        for number in value:
            if number not in self.known_journal():
                fail(f"no journal entry {number}")
        return list(value)


def apply_batch(review, state, sections, handlers):
    work = copy.deepcopy(state)
    batch = Batch(review, work)
    errors = []
    for name, (handler, many) in handlers.items():
        if name not in sections:
            continue
        entries = sections[name]
        if many:
            entries = entries if isinstance(entries, list) else [entries]
            if not entries:
                errors.append(f"{name}: an empty list (leave the key out instead)")
        else:
            entries = [entries]
        for index, data in enumerate(entries, 1):
            try:
                if not isinstance(data, dict):
                    fail("must be a JSON object")
                handler(batch, data)
            except Refusal as error:
                errors.append(f"{name}" + (f", entry {index}" if many else "") + f": {error}")
    if not errors:
        errors = claim_problems(work)
    if errors:
        fail(f"{len(errors)} error(s), nothing was recorded:\n  " + "\n  ".join(errors))
    for fact in work["facts"]:
        if fact.get("absence"):
            fact["origin"] = absence_origin(fact)
    return work, batch


def claim_problems(state):
    out = []
    for point in state["points"]:
        if point["claim"] is None:
            continue
        item = find(state["items"], point["claim"], "item")
        if item["kind"] == "claim" and item["result"] in POINT_CLAIM_RESULTS:
            continue
        status = item["result"] if item["kind"] == "claim" and item["result"] else "is not checked yet"
        out.append(f"point {point['id']} cites claim {item['id']}, which {status}: a point cites only a claim that diverges or "
                   "could not be checked (unverifiable); check the claim first, or take the claim out of the point (claim: null)")
    return out


def record_kinds(batch, data):
    allowed(data, KINDS_FIELDS, "kinds")
    state = batch.state
    if "none" in data:
        if "add" in data:
            fail("'add' and 'none' exclude each other: add the kinds that apply, or say why none applies")
        extra = sorted({q["set"] for q in state["questions"]} - set(PR_REVIEW["default_sets"]))
        if extra:
            fail(f"'none' cannot be chosen: the questions of {extra} are already asked")
        state["kinds_choice"] = {"none": text_of(data, "none")}
        batch.lines.append("kinds: none of the extra kinds applies")
        return
    chosen = parse_sets(",".join(string_list(data, "add")))
    if not chosen:
        fail("'add' needs at least one kind (or 'none' with the reason none applies)")
    names = [n for n in chosen if n not in {q["set"] for q in state["questions"]}]
    state["questions"] += question_entries(state, names, len(state["questions"]) + 1)
    state["kinds_choice"] = {"add": sorted({q["set"] for q in state["questions"]} - set(PR_REVIEW["default_sets"]))}
    batch.lines.append(f"added the questions of: {', '.join(names)}" if names else
                       f"kinds chosen: {', '.join(chosen)} (their questions were already asked)")


def record_classify(batch, data):
    allowed(data, CLASSIFY_FIELDS, "classify")
    state = batch.state
    item = find(state["items"], number_of(data, "item"), "item")
    if "split" in data:
        if "kind" in data:
            fail("'split' and 'kind' exclude each other: split the item first, then classify its parts")
        if item["kind"]:
            fail(f"item {item['id']} is already classified ({item['kind']}): only an item not classified yet can be split")
        parts = data["split"]
        if not isinstance(parts, list) or len(parts) < 2 or not all(isinstance(p, str) and p.strip() for p in parts):
            fail("'split' must be a list of at least two non-empty strings (the first stays on the item, the rest become new items)")
        item.setdefault("original", item["text"])
        item["text"] = parts[0].strip()
        created = []
        for text in parts[1:]:
            new = new_item(len(state["items"]) + 1, item["source"], item["author"], item["section"], text.strip())
            new["split_from"] = item["id"]
            state["items"].append(new)
            created.append(new["id"])
        batch.lines.append(f"item {item['id']} split: new item(s) {', '.join(str(n) for n in created)}")
        return
    kind = choice_of(data, "kind", KINDS)
    if kind != item["kind"]:
        citing = [f"point {p['id']} ({key})" for p in state["points"] for key in ("claim", "reopens", "from_item")
                  if p.get(key) == item["id"]]
        if citing:
            fail(f"item {item['id']} is cited by {', '.join(citing)}: its kind cannot change while a point cites it "
                 "(change the point first)")
        item.update(kind=kind, result=None, origin=None, journal=[], facts=[], evidence=None, no_point_reason=None,
                    compared=False, author_list=[], code_list=[], only_in_author_list=[], rests_on=None)
    batch.lines.append(f"item {item['id']}: {kind}")


def cmd_classify(args):
    review = Review(args)
    entries = load_input(args.input)
    with review.writing():
        state = review.load(False)
        review.state, batch = apply_batch(review, state, {"classify": entries}, {"classify": (record_classify, True)})
        review.save()
    for line in batch.lines:
        print(line)


def record_check(batch, data):
    allowed(data, CHECK_FIELDS, "a check")
    item = find(batch.state["items"], number_of(data, "item"), "item")
    if item["kind"] != "claim":
        fail(f"item {item['id']} is not a claim (it is {item['kind'] or 'unclassified'}): classify it first")
    result = choice_of(data, "result", CHECK_RESULTS)
    evidence = text_of(data, "evidence")
    origin, ids = None, []
    if result == "unverifiable":
        if "origin" in data or "journal" in data:
            fail("an unverifiable claim takes no 'origin' nor 'journal': its evidence says what was missing")
    else:
        if data.get("origin") not in CHECK_ORIGINS:
            fail(f"a claim that {result} needs 'origin': code (the evidence has file:line) or seen (with the journal entries)")
        origin = data["origin"]
        if origin == "code" and not LOCATION.search(evidence):
            fail("origin code needs file:line in 'evidence' (such as sync.py:44)")
        ids = batch.journal_ids(data, origin == "seen", "a claim checked by what we saw")
    facts = data.get("facts", [])
    if not isinstance(facts, list):
        fail("'facts' must be a list of fact numbers or refs (the facts the check rests on)")
    item.update(evidence=evidence, origin=origin, journal=ids, facts=[batch.fact(entry)["id"] for entry in facts])
    reason = data.get("no_point_reason")
    item["no_point_reason"] = reason.strip() if isinstance(reason, str) and reason.strip() else \
        (item["no_point_reason"] if result == "diverges" else None)
    item["result"] = result
    batch.lines.append(f"claim {item['id']}: {result}")


def string_list(data, key):
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        fail(f"'{key}' must be a list of non-empty strings")
    return [v.strip() for v in value]


def code_entries(data, author):
    value = data.get("code_list")
    if not isinstance(value, list) or not all(isinstance(v, (str, dict)) for v in value):
        fail("'code_list' must be a list of strings, or of {text, matches}")
    declared = {}
    for index, text in enumerate(author):
        declared.setdefault(normal(text), index)
    entries = []
    for entry in value:
        if isinstance(entry, str):
            text, match = entry.strip(), declared.get(normal(entry))
        else:
            allowed(entry, CODE_ENTRY_FIELDS, "an entry of code_list")
            text = text_of(entry, "text")
            if "matches" not in entry:
                match = declared.get(normal(text))
            elif entry["matches"] is None:
                match = None
            else:
                number = entry["matches"]
                if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= len(author):
                    fail("'matches' must be the number (from 1) of an item of author_list, or null")
                match = number - 1
        if not text:
            fail("'code_list' must be a list of non-empty strings")
        entries.append((text, match))
    return entries


def record_compare(batch, data):
    allowed(data, COMPARE_FIELDS, "a compare")
    state = batch.state
    item = find(state["items"], number_of(data, "item"), "item")
    if item["kind"] != "decision":
        fail(f"item {item['id']} is not a decision (it is {item['kind'] or 'unclassified'}): classify it first")
    rests_on = text_of(data, "rests_on")
    author = string_list(data, "author_list")
    entries = code_entries(data, author)
    for key, values in (("author_list", author), ("code_list", entries)):
        if not values:
            fail(f"'{key}' is empty: a compare puts what the author lists next to what the code does, both with at least one "
                 "entry (a decision with nothing to compare is a context)")
    used = {match for _, match in entries if match is not None}
    extras = [text for text, match in entries if match is None]
    item.update(compared=True, author_list=author, code_list=[text for text, _ in entries], rests_on=rests_on,
                only_in_author_list=[text for index, text in enumerate(author) if index not in used])
    created = []
    for text in extras:
        if not any(p["from_item"] == item["id"] and normal(p["title"]) == normal(text) for p in state["points"]):
            state["points"].append(new_point(len(state["points"]) + 1, text, item["id"]))
            created.append(f"point {len(state['points'])}: {text}")
    batch.lines.append(f"decision {item['id']} compared: {len(created)} candidate(s) created" + (f": {'; '.join(created)}" if created else "")
                       + (f"; listed by the author and not done by the code: {'; '.join(item['only_in_author_list'])}"
                          if item["only_in_author_list"] else ""))


def record_answer(batch, data):
    allowed(data, ANSWER_FIELDS, "an answer")
    status = choice_of(data, "status", STATUSES)
    question = find(batch.state["questions"], number_of(data, "question"), "question")
    fields = {"answer": None, "reason": None, "tried": None, "blocked_by": None, "not_checked": []}
    if "not_checked" in data:
        if status != "answered":
            fail("'not_checked' belongs only to an answered question: list what stayed unchecked inside the answer")
        listed = data["not_checked"]
        if not isinstance(listed, list) or not all(isinstance(v, str) and v.strip() for v in listed):
            fail("'not_checked' must be a list of non-empty strings")
        fields["not_checked"] = [v.strip() for v in listed]
    if status == "answered":
        fields["answer"] = text_of(data, "answer")
    elif status == "not-applicable":
        fields["reason"] = text_of(data, "reason")
    else:
        if not (isinstance(data.get("tried"), str) and data["tried"].strip() and isinstance(data.get("blocked_by"), str)
                and data["blocked_by"].strip()):
            fail("not-looked needs 'tried' (what was tried) and 'blocked_by' (what stopped it), both non-empty")
        fields["tried"], fields["blocked_by"] = data["tried"].strip(), data["blocked_by"].strip()
    question.update(status=status, **fields)
    batch.lines.append(f"question {question['id']}: {status}")


def record_fact(batch, data):
    allowed(data, FACT_FIELDS, "a fact")
    state = batch.state
    fact, given = None, data
    if "fact" in data:
        if "ref" in data:
            fail("'ref' names a new fact only: an amended fact keeps its number")
        fact = batch.fact(data["fact"])
        kept = ("text", "origin", "evidence", "journal", "absence") + UNVERIFIED_FIELDS
        data = {**{key: fact.get(key) for key in kept}, **data}
    ref = data.get("ref")
    if "ref" in data and (not isinstance(ref, str) or not ref.strip()):
        fail("'ref' must be a non-empty string, cited as it is in the same record (\"f1\")")
    if ref in batch.refs:
        fail(f"ref {ref!r} is used twice in this record")
    absence = data.get("absence") or False
    if not isinstance(absence, bool):
        fail("'absence' must be true or false")
    if fact and absence != bool(fact.get("absence")) and (fact["searches"] or reproductions(fact)):
        fail(f"fact {fact['id']} already has searches or reproductions: 'absence' cannot change now (they were read for the "
             "other kind of fact); record a new fact instead")
    text, evidence = text_of(data, "text"), text_of(data, "evidence")
    if absence:
        if "origin" in given:
            fail("an absence fact takes no 'origin': the script computes it from its searches and reproductions")
        origin = absence_origin(fact) if fact else "deduced"
    else:
        origin = choice_of(data, "origin", ORIGINS)
        if origin == "code" and not LOCATION.search(evidence):
            fail("a fact of origin code needs file:line in 'evidence' (such as sync.py:44)")
    ids = batch.journal_ids(data, origin == "seen" and not absence, "a fact we saw happen")
    extra = {}
    for key in UNVERIFIED_FIELDS:
        if key in given and given[key] is not None and origin != "unverified":
            fail(f"'{key}' belongs to an unverified fact (what was tried, what stopped it, at which step)")
        value = data.get(key) if origin == "unverified" else None
        if value is not None:
            value = choice_of(data, key, STOPPED_AT) if key == "stopped_at" else text_of(data, key)
        extra[key] = value
    if fact:
        fact.update(text=text, origin=origin, evidence=evidence, journal=ids, absence=absence, **extra)
        batch.lines.append(f"fact {fact['id']} amended ({origin})")
        return
    number = len(state["facts"]) + 1
    state["facts"].append({"id": number, "text": text, "origin": origin, "evidence": evidence, "journal": ids,
                           "absence": absence, **extra, "searches": [], "reproductions": []})
    if ref is not None:
        batch.refs[ref] = number
    batch.lines.append(f"fact {number} recorded ({origin})" + (f", ref {ref}" if ref is not None else ""))


def seen_now(fact, ids):
    if fact.get("absence"):
        return ""
    if fact["origin"] in WEAK:
        fact["origin"] = "seen"
        fact["journal"] = sorted(set(fact["journal"]) | set(ids))
        return f"; fact {fact['id']} is now seen"
    return ""


def record_search(batch, data):
    allowed(data, SEARCH_FIELDS, "a search")
    fact = batch.fact(data.get("fact"))
    where, period = text_of(data, "where"), text_of(data, "period")
    if "impossible" in data:
        if "result" in data:
            fail("'result' and 'impossible' exclude each other: a search either found a number or could not be made")
        if "complete" in data or "left_out" in data:
            fail("'complete' and 'left_out' belong to a search that was made (with result)")
        reason = text_of(data, "impossible")
        fact["searches"].append({"where": where, "period": period, "result": None, "impossible": reason,
                                 "journal": batch.journal_ids(data, False, "a search")})
        batch.lines.append(f"fact {fact['id']}: could not look in {where}, {period}: {reason}")
        return
    if "result" not in data:
        fail("'result' (how many were found, 0 when none) or 'impossible' (why the search could not be made) is required")
    count = number_of(data, "result")
    if count < 0:
        fail("'result' cannot be negative")
    if "complete" in data and "left_out" in data:
        fail("'complete' and 'left_out' exclude each other: either everything was searched, or say what was left out")
    if "complete" in data and data["complete"] is not True:
        fail("'complete' can only be true (everything in that place and period was searched); otherwise say what was left out (left_out)")
    left_out = text_of(data, "left_out") if "left_out" in data else None
    if count == 0 and "complete" not in data and left_out is None:
        fail("a search that found nothing needs its coverage: 'complete': true (everything in that place and period was searched) "
             "or 'left_out' (what was not searched)")
    ids = batch.journal_ids(data, count > 0, "a search that found something")
    fact["searches"].append({"where": where, "period": period, "result": count, "impossible": None, "journal": ids,
                             "complete": data.get("complete") is True, "left_out": left_out})
    line = f"fact {fact['id']}: looked in {where}, {period}: {count} found"
    if count > 0 and fact.get("absence"):
        line += f"; this contradicts fact {fact['id']}, which says it does not happen"
    batch.lines.append(line + (seen_now(fact, ids) if count > 0 else ""))


def record_reproduction(batch, data):
    allowed(data, REPRODUCTION_FIELDS, "a reproduction")
    fact = batch.fact(data.get("fact"))
    result = choice_of(data, "result", REPRODUCE)
    text = text_of(data, "text")
    on = data.get("on")
    if on not in REPRODUCE_ON and (result == "reproduced" or on is not None):
        fail("'on' must be 'system' (the code of the commit with the input of the case, a test of the repository, "
             "the environment) or 'imitation' (a script that recreates the behavior)")
    real = result == "reproduced" and on == "system"
    ids = batch.journal_ids(data, on == "system" and result != "not-possible", "a reproduction on the system")
    fact["reproductions"] = reproductions(fact) + [{"result": result, "on": on, "text": text, "journal": ids}]
    against = f"; this contradicts fact {fact['id']}, which says it does not happen" if real and fact.get("absence") else ""
    batch.lines.append(f"fact {fact['id']}: {result}" + (f" on {on}" if on else "") + against
                       + (seen_now(fact, ids) if real else ""))


def parse_links(batch, value):
    if not isinstance(value, list):
        fail("'links' must be a list of fact numbers, refs or {fact, depends}")
    links = []
    for entry in value:
        depends = True
        if isinstance(entry, dict):
            allowed(entry, LINK_FIELDS, "a link")
            depends = entry.get("depends", True) is not False
            entry = entry.get("fact")
        links.append({"fact": batch.fact(entry)["id"], "depends": depends})
    return links


def parse_drop(batch, point, value):
    if value is None:
        return None
    if not isinstance(value, dict):
        fail("'drop' must be an object {reason, ...} (or null to undo it): {reason: refuted, facts: [..]} | "
             "{reason: duplicate, point: n} | {reason: no-concrete-case, tried: \"..\"}")
    reason = choice_of(value, "reason", DROP_REASONS)
    allowed(value, DROP_FIELDS[reason], f"a drop ({reason})")
    if reason == "refuted":
        facts = value.get("facts")
        if not isinstance(facts, list) or not facts:
            fail("a refuted drop needs 'facts': the facts that refute the point (numbers or refs)")
        return {"reason": reason, "facts": [batch.fact(entry)["id"] for entry in facts]}
    if reason == "duplicate":
        target = find(batch.state["points"], number_of(value, "point"), "point")
        if target["id"] == point["id"]:
            fail("a point cannot be a duplicate of itself")
        return {"reason": reason, "point": target["id"]}
    return {"reason": reason, "tried": text_of(value, "tried")}


def record_point(batch, data):
    allowed(data, POINT_FIELDS, "the point")
    state = batch.state
    if "point" in data:
        point = find(state["points"], number_of(data, "point"), "point")
    else:
        point = new_point(len(state["points"]) + 1, text_of(data, "title"))
    if "title" in data:
        point["title"] = text_of(data, "title")
    if "category" in data:
        point["category"] = choice_of(data, "category", CATEGORIES)
    if "relation" in data:
        point["relation"] = choice_of(data, "relation", RELATIONS)
    if "claim" in data:
        if data["claim"] is None:
            point["claim"] = None
        else:
            item = find(state["items"], number_of(data, "claim"), "item") if any(
                i["id"] == data["claim"] for i in state["items"]) else fail(f"claim: no item {data['claim']}")
            if item["kind"] != "claim":
                fail(f"claim: item {item['id']} is not a claim (it is {item['kind'] or 'unclassified'})")
            point["claim"] = item["id"]
    if "reopens" in data:
        if data["reopens"] is None:
            point["reopens"] = None
        else:
            target = find(state["items"], number_of(data, "reopens"), "item")
            if target["kind"] != "decision":
                fail(f"reopens: item {target['id']} is not a decision (it is {target['kind'] or 'unclassified'})")
            point["reopens"] = target["id"]
    if "new_fact" in data:
        point["new_fact"] = None if data["new_fact"] is None else batch.fact(data["new_fact"])["id"]
    if "links" in data:
        point["links"] = parse_links(batch, data["links"])
    for key in FIVE + ("note",):
        if key in data:
            point[key] = text_of(data, key)
    if "drop" in data:
        point["drop"] = parse_drop(batch, point, data["drop"])
    if "two_readings" in data:
        point["two_readings"] = bool(data["two_readings"])
    if "readings" in data:
        point["readings"] = string_list(data, "readings")
    if "exits" in data:
        exits = data["exits"]
        if not isinstance(exits, dict):
            fail("'exits' must be an object with 'code' and 'statement'")
        allowed(exits, EXIT_FIELDS, "'exits'")
        point["exits"] = {**point["exits"], **{k: text_of(exits, k) for k in exits}}
    if "point" not in data:
        state["points"].append(point)
    batch.lines.append(f"point {point['id']} recorded ({group(state, point) or 'not graded yet'})")


def record_path(batch, data):
    allowed(data, PATH_FIELDS, "the path")
    steps, consumers = data.get("steps", []), data.get("consumers", [])
    if not isinstance(steps, list) or not isinstance(consumers, list):
        fail("'steps' and 'consumers' must be lists")
    if not all(isinstance(entry, dict) for entry in steps + consumers):
        fail("each step and each consumer is a JSON object")
    for step in steps:
        allowed(step, STEP_FIELDS, "a step")
    for consumer in consumers:
        allowed(consumer, CONSUMER_FIELDS, "a consumer")
    batch.state["path"] = {
        "steps": [{"name": text_of(s, "name"), "note": text_of(s, "note"), "mark": choice_of(s, "mark", ("changed", "fail", "none"))
                   if "mark" in s else "none"} for s in steps],
        "consumers": [{"who": text_of(c, "who"), "what": text_of(c, "what"), "mentioned": bool(c.get("mentioned"))} for c in consumers]}
    batch.lines.append(f"path recorded: {len(steps)} steps, {len(consumers)} consumers")


def point_line(state, point):
    kind = group(state, point) or "none"
    mark = seal(state, point)
    attempt = isinstance(point["drop"], dict) and kind != "dropped"
    return f"point {point['id']} [{kind}] {point['title']}" + (f" (seal: {mark})" if mark else "") \
        + (f" (drop {point['drop']['reason']} does not hold)" if attempt else "")


def summary_lines(state, language):
    lines = [f"review {state['pr']['repository']}#{state['pr'].get('number') or state['pr']['title']} round {state['round']} "
             f"commit {(state['pr']['commit'] or '')[:7]}" + (" [closed]" if state["closed"] else "")]
    for item in state["items"]:
        lines.append(f"item {item['id']} [{item['source']}] {item['kind'] or 'unclassified'}"
                     + (f" {item['result']}" if item["result"] else "") + f": {short(item['text'])}")
    for question in state["questions"]:
        lines.append(f"question {question['id']} ({question['key']}) {question['status'] or 'open'}: {short(question_text(question, language), 80)}")
    if state.get("before"):
        lines += [f"before the diff, {key}: {short(value, 200)}" for key, value in state["before"].items() if value]
    for fact in state["facts"]:
        tries = ", ".join(f"{r['result']} on {r['on']}" if r.get("on") else r["result"] for r in reproductions(fact))
        lines.append(f"fact {fact['id']} [{fact['origin']}] {short(fact['text'])} ({len(fact['searches'])} searches"
                     f"{', reproduction: ' + tries if tries else ''})")
    lines += [point_line(state, p) for p in state["points"]]
    waiting = pending(state, language)
    result = verdict(state)
    lines.append(f"verdict: {result}" if result else f"verdict: not yet ({len(waiting)} pending)")
    lines.append(f"skipped: {skipped_text(state)}")
    return lines


def cmd_pending(args):
    review = Review(args)
    state = review.load(True)
    waiting = pending(state, review.language)
    print(f"pending: {len(waiting)}")
    for line in waiting:
        print(f"- {line}")
    for line in warnings(state):
        print(f"warning: {line}")


def cmd_show(args):
    review = Review(args)
    state = review.load(True)
    if args.item is not None:
        item = find(state["items"], args.item, "item")
        lines = [f"item {item['id']} ({where(item)})" + (f", by {item['author']}" if item.get("author") else "")
                 + f": {item['kind'] or 'unclassified'}" + (f" {item['result']}" if item["result"] else ""), whole(item["text"])]
        for key in ("evidence", "no_point_reason", "rests_on"):
            if item.get(key):
                lines.append(f"{key}: {item[key]}")
        if item.get("original"):
            lines += ["collected text, before the split:", whole(item["original"])]
        if item.get("split_from"):
            lines.append(f"split from item {item['split_from']}")
        print("\n".join(lines))
        return
    print("\n".join(summary_lines(state, review.language)))


def locked_comments(review, state):
    path = os.path.join(review.folder, COMMENTS_FILE)
    if not os.path.exists(path):
        if state["comments"].get("count"):
            fail(f"{path} is missing, and the review collected {state['comments']['count']} comment(s): restore it from a copy, "
                 "or the user writes it as [] to go on without them")
        return state["comments"].get("locked") or []
    try:
        with open(path, encoding="utf-8") as handle:
            comments = json.load(handle)
    except (OSError, ValueError) as error:
        fail(f"cannot read {path} ({error}): restore it from a copy, or the user removes it to go on without the comments")
    if not isinstance(comments, list) or not all(isinstance(c, dict) and isinstance(c.get("body"), str) for c in comments):
        fail(f"{path} is not a list of comments {{author, bot, where, body}}: restore it from a copy, or the user removes it "
             "to go on without the comments")
    return comments


def cmd_comments(args):
    review = Review(args)
    with review.writing():
        state = review.load(False)
        open_questions = [q for q in state["questions"] if not q["status"]]
        if open_questions:
            fail(f"{len(open_questions)} unanswered question(s): the comments of other reviewers are released only after every question has an answer")
        locked = locked_comments(review, state)
        state["comments"]["released"] = True
        review.save()
    if not locked:
        print("no comments from other reviewers")
    for comment in locked:
        if comment.get("bot") and not args.bots:
            print(f"[{comment['author']}, {comment['where']}] automated comment, {len(comment['body'])} characters "
                  "(run again with --bots to read it)")
        else:
            print(f"[{comment['author']}, {comment['where']}] {comment['body']}")


def record_before(batch, data):
    allowed(data, BEFORE_FIELDS, "'before'")
    batch.state["before"] = {key: (text_of(data, key) if key in data or key in ("problem", "mechanism") else None) for key in BEFORE_FIELDS}
    batch.lines.append("before the diff recorded")


def record_plain(batch, data):
    allowed(data, PLAIN_FIELDS, "'plain'")
    batch.state["plain"] = {key: text_of(data, key) for key in PLAIN_FIELDS}
    batch.lines.append("in a few words recorded")


RECORD = {"kinds": (record_kinds, False), "facts": (record_fact, True), "searches": (record_search, True),
          "reproductions": (record_reproduction, True), "checks": (record_check, True), "compares": (record_compare, True),
          "answers": (record_answer, True), "points": (record_point, True), "before": (record_before, False),
          "path": (record_path, False), "plain": (record_plain, False)}


def cmd_record(args):
    review = Review(args)
    data = read_input(args.input)
    if not isinstance(data, dict):
        fail(f"record takes one JSON object with any of {list(RECORD)}")
    allowed(data, tuple(RECORD), "record")
    if not data:
        fail(f"nothing to record: give at least one of {list(RECORD)}")
    with review.writing():
        state = review.load(False)
        review.state, batch = apply_batch(review, state, data, RECORD)
        review.state["last_record_journal"] = max(batch.known_journal(), default=0)
        review.save()
    for line in batch.lines:
        print(line)
    if batch.refs:
        print("refs: " + ", ".join(f"{ref} = fact {number}" for ref, number in batch.refs.items()))


def cmd_resume(args):
    review = Review(args)
    state = review.load(False)
    session = session_id()
    if not review_watch.valid_session(session):
        fail("resume needs CLAUDE_CODE_SESSION_ID (run it from the Claude Code session that does the review): "
             "without it no session can be bound")
    if refuse_second_review(review, session):
        print(f"resumed: the review {review.key} is already bound to session {session}")
        return
    moved = review_watch.deactivate(review.folder)
    review_watch.activate(review.folder, review.workspace, review.key, session)
    print(f"resumed: the review {review.key} is bound to session {session}"
          + (f" (released {moved} other session(s))" if moved else ""))
    waiting = [item for item in state["items"] if not item["kind"]]
    print("hooks: every investigation call of this session is recorded in the journal"
          + (f", and blocked until the {len(waiting)} unclassified item(s) are classified" if waiting else ""))


def cmd_abandon(args):
    review = Review(args)
    removed = review_watch.deactivate(review.folder)
    if removed:
        print(f"abandoned: {removed} pointer(s) removed, the hooks no longer watch this review; the files stay in {review.folder}")
    else:
        print(f"abandoned: no session was watching this review; the files stay in {review.folder}")


def esc(text):
    return html.escape(str(text), quote=True)


TABLE_RULE = re.compile(r"\|(?:(?:\s*:?-{2,}:?\s*|:?-:?)\|)+")
PIPE = re.compile(r"(?<!\\)\|")


def table_parts(text):
    rule = TABLE_RULE.search(text)
    if not rule:
        return [text]
    columns = rule.group().count("|") - 1
    before = PIPE.split(text[:rule.start()])
    if len(before) < columns + 2 or before[-1].strip():
        return [text]
    rows, rest = [before[-columns - 1:-1]], text[rule.end():]
    while rest.lstrip().startswith("|"):
        cells = PIPE.split(rest.lstrip()[1:], maxsplit=columns)
        if len(cells) <= columns:
            return [text]
        rows.append(cells[:columns])
        rest = cells[columns]
    after = table_parts(rest)
    if PIPE.search(re.sub(r"`[^`\n]*`", "", after[0])):
        return [text]
    return ["|".join(before[:-columns - 1]), rows] + after


def inline(text):
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", esc(text))
    return re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", text)


def table_html(rows):
    head, *body = [[inline(cell.strip().replace("\\|", "|")) for cell in row] for row in rows]
    return ('<div class="wrap"><table><thead><tr>' + "".join(f"<th>{cell}</th>" for cell in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in body) + "</tbody></table></div>")


def md(text):
    out = []
    for index, piece in enumerate(re.split(r"```[^\n]*\n(.*?)\n?```", str(text if text is not None else ""), flags=re.S)):
        if index % 2:
            out.append(f"<pre><code>{esc(piece)}</code></pre>")
        else:
            out += [inline(p) if isinstance(p, str) else table_html(p) for p in table_parts(piece)]
    return "".join(out)


def chip(words, origin):
    return f'<span class="chip {CHIP[origin]}">{esc(words["origins"][origin])}</span>'


def part(heading, inner):
    return f'<div class="part"><h4>{esc(heading)}</h4>{inner}</div>'


def fact_html(fact, words, muted=""):
    extra = ""
    for s in fact["searches"]:
        if s.get("impossible"):
            line = words["searched_impossible"].format(where=s["where"], period=s["period"], reason=s["impossible"])
        else:
            line = words["searched"].format(where=s["where"], period=s["period"], count=s["result"])
            if s.get("left_out"):
                line += f" ({words['left_out'].format(what=s['left_out'])})"
            elif s.get("complete"):
                line += f" ({words['complete']})"
        extra += f"<br>{esc(line)}"
    for r in reproductions(fact):
        if r["result"] == "reproduced" and r.get("on") == "imitation":
            label = words["repro_imitation"]
        else:
            label = words["repro"][r["result"]] + (f" ({words['repro_system']})" if r.get("on") == "system" else "")
        extra += f"<br>{esc(label)}: {md(r['text'])}"
    if fact.get("tried"):
        extra += f"<br>{esc(words['tried'])}: {md(fact['tried'])}"
    if fact.get("blocked_by"):
        extra += f"<br>{esc(words['blocked'])}: {md(fact['blocked_by'])}"
    if fact.get("stopped_at"):
        extra += f"<br>{esc(words['stopped_at'])}: {esc(words['stopped'][fact['stopped_at']])}"
    return f"<li>{chip(words, fact['origin'])} {md(fact['text'])}: {md(fact['evidence'])}{extra}{muted}</li>"


def drop_proof(state, point, words):
    drop = point["drop"]
    if drop["reason"] == "refuted":
        return "<ul>" + "".join(fact_html(find(state["facts"], n, "fact"), words) for n in drop["facts"]) + "</ul>"
    if drop["reason"] == "duplicate":
        target = next((p for p in state["points"] if p["id"] == drop["point"]), None)
        return f"<div>{esc(target['title'] if target else drop['point'])}</div>"
    return f"<div>{esc(words['tried'])}: {md(drop['tried'])}</div>"


def point_html(state, point, number, words):
    origin = seal(state, point)
    claim = next((i for i in state["items"] if i["id"] == point["claim"]), None)
    links = []
    for link in point["links"]:
        fact = find(state["facts"], link["fact"], "fact")
        muted = f" ({esc(words['not_decisive'])})" if not link["depends"] else ""
        links.append(fact_html(fact, words, muted))
    exits, kind = point["exits"], group(state, point)
    ask = f"<div><b>{esc(words['ask'])}:</b> {md(point['ask'])}</div>"
    if exits:
        ask += "<ul>" + "".join(f"<li>{esc(words['exit_' + key])}: {md(exits.get(key))}</li>" for key in EXIT_FIELDS) + "</ul>"
    weak, proof = md(point["weak_point"]), []
    if claim:
        proof.append(part(words["states"], f"<div>{md(claim['text'])}</div>"))
    if point["two_readings"]:
        proof.append(part(words["readings"], "<ul>" + "".join(f"<li>{esc(r)}</li>" for r in point["readings"]) + "</ul>"))
    proof.append(part(words["comes"], "<ul>" + "".join(links) + "</ul>"))
    if isinstance(point["drop"], dict):
        reason = words["drop_reasons"][point["drop"]["reason"]]
        weak += f'<div class="soft">{esc(words["drop_attempt"].format(reason=reason))}{drop_proof(state, point, words)}</div>'
    shown = "".join(f"<dt>{esc(label)}</dt><dd>{text}</dd>" for label, text in (
        (words["what"], md(point["case"])), (words["ifnot"], md(point["if_nothing"])), (words["weak"], weak)))
    return (f'<article class="card finding"><div class="tags"><span class="tag {kind}">{esc(words[kind])}</span>{chip(words, origin)}</div>'
            f'<h3>{number}. {esc(point["title"])}</h3><dl>{shown}</dl><div class="ask">{ask}</div>'
            f'<details class="proof"><summary>{esc(words["see_proof"])}</summary>{"".join(proof)}</details></article>')


def section(title, inner):
    return f"<section><h2>{esc(title)}</h2>{inner}</section>"


def fold(title, inner, count=0):
    counted = f"{title} ({count})" if count else title
    return f'<details class="fold"><summary>{esc(counted)}</summary><div>{inner}</div></details>'


def note_card(state, point, words, number=None):
    title = f"{number}. {point['title']}" if number else point["title"]
    source = next((i for i in state["items"] if i["id"] == point["from_item"]), None) if point["from_item"] else None
    return (f'<article class="card"><h3>{esc(title)}</h3>'
            + (f"<div>{md(point['note'])}</div>" if point["note"] else "")
            + (f'<div class="soft">{esc(words["from_decision"])}: {md(source["text"])}</div>' if source else "") + "</article>")


def plain(lines):
    return '<ul class="plain">' + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"


def build_page(state, result, words, language):
    with open(os.path.join(ROOT, "templates", "review", "page.html"), encoding="utf-8") as handle:
        template = handle.read()
    marker = "<main>"
    head = template[:template.index(marker) + len(marker)]
    pr = state["pr"]
    title = f"PR #{pr['number']}: {pr['title']}" if pr["number"] else pr["title"]
    head = head.replace("{{LANG}}", esc(language)).replace("{{TITLE}}", esc(f"{words['page_title']}: {title}"))
    groups = {}
    for point in state["points"]:
        groups.setdefault(group(state, point), []).append(point)
    total = sum(skipped(state).values())
    summary = words["summary"].format(fix=len(groups.get("fix", [])), test=len(groups.get("test", []))) \
        + (words["skipped"].format(count=total) if total else "")
    issue = state["issue"]["key"] if state["issue"] and state["issue"].get("key") else words["no_issue"]
    said, before = state.get("plain") or {}, state.get("before") or {}
    link = f' · <a href="{esc(pr["url"])}">{esc(words["open_pr"])}</a>' if re.match(r"https?://", pr.get("url") or "") else ""
    out = [f'<header><p class="soft small">{esc(pr["repository"])} · {esc(issue)} · {esc(state["opened"])}</p><h1>{esc(title)}</h1>'
           f'<p class="soft small">{esc(words["lead"].format(commit=(pr["commit"] or "")[:7], base=pr["base"] or ""))}{link}</p>'
           f'<div class="card verdict {words["verdict_class"][result]}"><strong>{esc(words["verdicts"][result])}</strong>'
           + (f"<div>{md(said['verdict'])}</div>" if said.get("verdict") else "")
           + f'<p class="small">{esc(summary)}</p></div></header>']
    opening = [(label, text) for label, text in ((words["before_labels"]["problem"], before.get("problem")),
                                                 (words["short_labels"]["pr"], said.get("pr"))) if text]
    if opening:
        out.append(f'<section class="short"><h2>{esc(words["short"])}</h2><dl>'
                   + "".join(f"<dt>{esc(label)}</dt><dd>{md(text)}</dd>" for label, text in opening) + "</dl></section>")
    acting = groups.get("fix", []) + groups.get("test", [])
    if acting:
        out.append(section(words["action"], "".join(point_html(state, p, n, words) for n, p in enumerate(acting, 1))
                           + f'<p class="answers">{esc(words["answers"])}</p>'))
    if groups.get("suggestion"):
        out.append(section(words["suggestion"], "".join(
            note_card(state, p, words, n) for n, p in enumerate(groups["suggestion"], len(acting) + 1))))
    for key in ("already", "outside"):
        if groups.get(key):
            out.append(section(words[key], "".join(note_card(state, p, words) for p in groups[key])))
    decisions = []
    for item in state["items"]:
        if item["kind"] == "decision":
            line = f"{md(item['text'])}<br>{esc(words['rests_on'])}: {md(item['rests_on'])}"
            line += "".join(f"<br>{esc(words['only_author'])}: {esc(t)}" for t in item["only_in_author_list"])
            extra = [p for p in state["points"] if p["from_item"] == item["id"] and not drop_holds(state, p)]
            if not item["only_in_author_list"] and not extra:
                line += f"<br>{esc(words['matches'])}"
            decisions.append(line)
    checked = []
    for entry in checked_entries(state):
        if "kind" in entry:
            checked.append((entry["text"], entry["evidence"]))
        else:
            checked.append((question_text(entry, language), entry["answer"]))
    folds = [fold(words["checked"], '<div class="checked">' + "".join(
        f'<div><div class="claim">{md(c)}</div><div class="soft">{md(r)}</div></div>' for c, r in checked) + "</div>", len(checked))]
    diverging = [i for i in state["items"] if i["kind"] == "claim" and i["result"] == "diverges" and i["no_point_reason"]]
    if diverging:
        folds.append(fold(words["diverges_title"], plain(
            f"{md(i['text'])}<br>{md(i['evidence'])}<br>{esc(words['diverges_reason'])}: {md(i['no_point_reason'])}" for i in diverging),
            len(diverging)))
    unverifiable = [i for i in state["items"] if i["result"] == "unverifiable"]
    if unverifiable:
        folds.append(fold(words["proof"], plain(
            f"{md(i['text'])}<br>{esc(words['unverifiable'])}: {md(i['evidence'])}" for i in unverifiable), len(unverifiable)))
    if decisions:
        folds.append(fold(words["decisions"], plain(decisions), len(decisions)))
    rest = [(key, value) for key, value in before.items() if value and key != "problem"]
    if rest:
        folds.append(fold(words["before"], plain(f"<strong>{esc(words['before_labels'][k])}</strong>: {md(v)}" for k, v in rest)))
    if state["path"] and (state["path"]["steps"] or state["path"]["consumers"]):
        steps = "".join(
            f'<li class="{s["mark"] if s["mark"] != "none" else ""}"><span class="step-name">{esc(s["name"])}'
            + (f' <span class="tag {"pr" if s["mark"] == "changed" else "falha"}">{esc(words["tag_pr"] if s["mark"] == "changed" else words["tag_fail"])}</span>' if s["mark"] != "none" else "")
            + f'</span><span class="step-note">{esc(s["note"])}</span></li>' for s in state["path"]["steps"])
        inner = f'<ol class="path">{steps}</ol>' if steps else ""
        if state["path"]["consumers"]:
            inner += f'<h3>{esc(words["consumers"])}</h3>' + plain(
                f"{esc(c['who'])}: {esc(c['what'])} ({esc(words['mentioned'] if c['mentioned'] else words['not_mentioned'])})"
                for c in state["path"]["consumers"])
        folds.append(fold(words["path"], inner))
    left =[f"{esc(question_text(q, language))}<br>{esc(words['tried'])}: {esc(q['tried'])}<br>{esc(words['blocked'])}: {esc(q['blocked_by'])}"
            for q in state["questions"] if q["status"] == "not-looked"]
    left += [f"{esc(question_text(q, language))}<br>{md(n)}" for q in state["questions"] for n in q.get("not_checked") or []]
    if left or not unverifiable:
        folds.append(fold(words["notlooked"], plain(left or [esc(words["nothing_left"])]), len(left)))
    if groups.get("dropped"):
        folds.append(fold(words["dropped"], plain(
            f"<strong>{esc(p['title'])}</strong>: {esc(words['drop_reasons'][p['drop']['reason']])}{drop_proof(state, p, words)}"
            for p in groups["dropped"]), len(groups["dropped"])))
    out.append(section(words["details"], "".join(folds)))
    unused = unused_facts(state)
    if unused:
        listed_facts = "; ".join(f"{md(f['text'])} ({md(f['evidence'])})" for f in unused)
        out.append(f'<div class="unused">{esc(words["unused"]).replace("{facts}", listed_facts)}</div>')
    out.append(f'<footer>{esc(words["footer"])}</footer>')
    return head + "\n" + "\n".join(out) + "\n</main>\n</body>\n</html>\n"


def build_record(state, result, words):
    pr = state["pr"]
    lines = ["---", "type: Review", f"title: {json.dumps(pr['title'], ensure_ascii=False)}", f"pr: {pr['repository']}#{pr['number'] or state['key']}",
             f"commit: {pr['commit']}", f"round: {state['round']}", f"verdict: {result}", f"timestamp: {today()}", "---", "",
             f"# {words['record_points']}"]
    if state.get("plain"):
        lines[-1:-1] = [f"# {words['short']}"] + [f"- {words['short_labels'][k]}: {state['plain'][k]}" for k in PLAIN_FIELDS] + [""]
    for point in state["points"]:
        kind = group(state, point)
        if kind in ("fix", "test"):
            lines.append(f"- {kind}: {point['title']} ({words['closes']}: {point['ask']})")
        elif kind != "dropped":
            lines.append(f"- {kind}: {point['title']}")
    lines += ["", f"# {words['record_skipped']}"]
    language = "pt-BR" if words is WORDS["pt-BR"] else "en"
    lines += [f"- {question_text(q, language)}: {q['tried']}; {q['blocked_by']}" for q in state["questions"] if q["status"] == "not-looked"]
    lines += [f"- {i['text']}: {i['evidence']}" for i in state["items"] if i["result"] == "unverifiable"]
    lines += [f"- {question_text(q, language)}: {n}" for q in state["questions"] for n in q.get("not_checked") or []]
    dropped = [p for p in state["points"] if group(state, p) == "dropped"]
    if dropped:
        lines += ["", f"# {words['record_dropped']}"]
        for point in dropped:
            drop = point["drop"]
            if drop["reason"] == "refuted":
                proof = "; ".join(f"{f['text']} ({f['evidence']})" for f in (find(state["facts"], n, "fact") for n in drop["facts"]))
            elif drop["reason"] == "duplicate":
                proof = find(state["points"], drop["point"], "point")["title"]
            else:
                proof = drop["tried"]
            lines.append(f"- {point['title']}: {words['drop_reasons'][drop['reason']]}: {proof}")
    return "\n".join(lines) + "\n"


def cmd_close(args):
    review = Review(args)
    with review.writing():
        close(review)


def close(review):
    state = review.load(False)
    waiting = pending(state, review.language)
    if waiting:
        fail(f"{len(waiting)} pending: the review closes only with none left\n  " + "\n  ".join(waiting))
    result = verdict(state)
    state["key"] = review.key
    page = build_page(state, result, review.words, review.language)
    record = build_record(state, result, review.words)
    state["closed"] = True
    state["rounds"].append({"round": state["round"], "commit": state["pr"]["commit"], "verdict": result,
                            "points": [{"id": p["id"], "title": p["title"], "group": group(state, p), "ask": p["ask"]} for p in state["points"]]})
    page_name, record_name = review.words["files"]
    for name, text in ((page_name, page), (record_name, record)):
        with open(os.path.join(review.folder, name), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        print(f"created: {os.path.abspath(os.path.join(review.folder, name))}")
    review.save()
    review_watch.deactivate(review.folder)
    print(f"verdict: {result}")
    print(f"skipped: {skipped_text(state)}")


COMMANDS = {"classify": cmd_classify, "record": cmd_record, "pending": cmd_pending, "show": cmd_show, "comments": cmd_comments,
            "close": cmd_close, "resume": cmd_resume, "abandon": cmd_abandon}


def listed(values):
    return " | ".join(values)


def help_text(name):
    sets = [n for n in PR_REVIEW["question_sets"] if n not in PR_REVIEW["default_sets"]]
    sources = {
        "open": [
            "Collects the pull request (or a range of commits), the Issue and the comments of other reviewers into a review folder.",
            "The comments stay locked in comments.locked.json until every question is answered (see `comments`). A code block stays with",
            "the paragraph that introduces it; rules, link definitions (to a URL) and the tool footer at the end are dropped, nothing else;",
            "a heading becomes the section of the items under it (an item itself when nothing is under it); the titles of the PR and of",
            "the Issue are the last items. Each item is printed whole, with its section. Bots are told apart from people.",
            "--pr <link>      reviews the PR of the link (gh -R owner/repo), whatever the current folder. When another repository's PR",
            "                 of the same number is already reviewed in the workspace, the key is <repository>-<number>.",
            "Also binds the review to this session (CLAUDE_CODE_SESSION_ID) for the hooks: from now on every investigation call of the session",
            "is written to the journal, and is blocked while an item is not classified. Without the session id no hooks watch the review",
            "(run `resume` from the session). A session watches one review at a time: close or abandon the first before opening another.",
            f"--kinds a,b      extra question sets, chosen from: {listed(sets)} (the core questions are always asked)",
            "--issue-file     JSON with the Issue: {key, title, description, comments: [{author, body}]}",
            "Example:  devflow review-memory open --workspace ABC-1 --pr 123 --issue-file /tmp/issue.json --kinds flow,screen",
        ],
        "classify": [
            f"Every collected item is one of: {listed(KINDS)}. A claim is checked, a decision is compared with the code, a context is only read.",
            "Input: a list of {item, kind}. Changing the kind of an item clears what was recorded on it.",
            "{item, split: [text, ...]} (instead of kind) splits an item that holds several statements, with at least two parts: the first stays on",
            "the item, the others become new items (split_from keeps the origin), and the item keeps its collected text in `original`.",
            "Only an item not classified yet can be split. All or nothing: with any error nothing is recorded.",
            'Example: [{"item": 1, "kind": "claim"}, {"item": 2, "kind": "decision"}, {"item": 3, "split": ["The job retries.", "The job logs each retry."]}]',
        ],
        "record": [
            "Records any mix of records in one call: one JSON object, every key optional, each list a list of objects. All or nothing: the whole batch",
            "is checked first; with any error every error is listed and nothing is recorded. An unknown key, anywhere, is an error.",
            "",
            f"facts          [{{ref?, text, origin, evidence, journal?}}] a new fact. origin: {listed(ORIGINS)}.",
            "               seen needs `journal`: the ids of the journal entries (the hook records every investigation call) that show it;",
            "               code keeps file:line in `evidence`. deduced and unverified are weak: a point resting on one goes to the tests group",
            "               until a search and a reproduction support it.",
            "               ref (\"f1\") names a new fact inside the batch: cite it as \"f1\" in links, searches, reproductions and new_fact;",
            "               the output gives its number. {fact: n, ...} amends fact n with the same rules as creating it (a promotion can be undone).",
            "               absence: true marks a fact that says something does not happen: it takes no origin, the script computes it",
            "               (seen with a complete search at 0, or not reproduced on the system; deduced otherwise; a search above 0 or a reproduction on the system contradicts it;",
            "               once it has searches or reproductions, absence cannot change).",
            f"               An unverified fact a conclusion depends on needs tried, blocked_by and stopped_at ({listed(STOPPED_AT)}).",
            "searches       [{fact, where, period, result | impossible, complete | left_out, journal?}] a search for the fact already happening.",
            "               result is how many were found; above 0 it needs `journal` and promotes a weak fact to seen. At 0 it needs its",
            "               coverage: complete: true (everything in that place and period) or left_out (what was not searched). impossible is",
            "               the reason the search could not be made (instead of result): it is not a zero.",
            f"reproductions  [{{fact, result, on, text, journal?}}] an attempt to reproduce without writing anything. result: {listed(REPRODUCE)}.",
            f"               on: {listed(REPRODUCE_ON)}. system is the committed code with the input of the case, a test of the repository or the",
            "               environment: reproduced there needs `journal` and promotes the fact to seen. imitation is a script that recreates",
            "               the behavior: kept as support, the fact stays deduced and the page shows the difference.",
            f"checks         [{{item, result, origin, evidence, journal?, facts?, no_point_reason?}}] a claim against the code and the environment.",
            f"               result: {listed(CHECK_RESULTS)}. holds and diverges need origin: {listed(CHECK_ORIGINS)}; code needs file:line in",
            "               evidence, seen needs `journal`. unverifiable takes no origin: its evidence says what was missing. facts: the facts",
            "               the check rests on (numbers or refs). A diverging claim needs a point (with claim) or a no_point_reason.",
            "compares       [{item, author_list: [text], code_list: [text | {text, matches}], rests_on}] the author's list for a decision against",
            "               what the code does. matches: the number (from 1) of the author's item, or null for something the author did not list",
            "               (it becomes a candidate point). Without matches, equal texts are matched. Neither list can be empty.",
            f"answers        [{{question, status, ...}}] status: {listed(STATUSES)}. answered needs `answer` (and may list `not_checked`: what stayed",
            "               unchecked); not-applicable needs `reason`; not-looked needs `tried` and `blocked_by`.",
            "points         [{point?, title, ...}] without `point` a new point; with `point: n` it amends it (fields merged).",
            f"               category: {listed(CATEGORIES)}. relation: {listed(RELATIONS)} (not for outside-list and unrelated).",
            "               claim (the item number of a claim that diverges or is unverifiable), links: [fact | ref | {fact, depends}] (depends false: shown,",
            f"               not decisive), {', '.join(FIVE)} (the five items), two_readings and readings, exits: {{code, statement}} (both ways out),",
            "               note (required for outside-list, unrelated and preexisting points),",
            "               drop: {reason: refuted, facts: [..]} | {reason: duplicate, point: n} | {reason: no-concrete-case, tried} | null (undo).",
            "               refuted holds only when every fact is strong (code with file:line, seen with a reproduction on the system, or a",
            "               strong absence, with no partial search); otherwise the point stays graded by its links and owes all its items.",
            "               duplicate holds while the other point is not dropped, is not in a cycle of duplicates with it, and is in a",
            "               group at least as heavy (fix > test > the rest).",
            "               reopens (a decision of the author the point reopens) with new_fact (the fact that defeats the reason it rests on).",
            "before         {problem, mechanism, how_to_tell?, declared?, issue_vs_pr?} what is known before the diff.",
            "plain          {pr, verdict} what the PR does and the verdict, one plain sentence each, for a reader who will not read",
            "               the code; the page opens with them (In a few words).",
            "path           {steps: [{name, note, mark}], consumers: [{who, what, mentioned}]} mark: changed (the PR changes it), fail (where it",
            "               fails) or none.",
            f"kinds          {{add: [..]}} adds the questions of more kinds of change, chosen from: {listed(sets)};",
            "               or {none: \"why none applies\"}. The review closes only after one of them (kinds given to `open` count once added).",
            "",
            "example (stdin, with a quoted delimiter so the shell expands nothing):",
            "  devflow review-memory record --workspace ABC-1 --pr 123 --input - <<'EOF'",
            '  {"facts": [{"ref": "f1", "text": "the retry skips timeouts", "origin": "code", "evidence": "sync.py:44"},',
            '             {"fact": 2, "origin": "seen", "journal": [12]}],',
            '   "searches": [{"fact": "f1", "where": "the error log", "period": "30 days", "result": 0, "complete": true}],',
            '   "checks": [{"item": 1, "result": "holds", "origin": "code", "evidence": "sync.py:40"}],',
            '   "answers": [{"question": 2, "status": "answered", "answer": "only the nightly job calls it"}],',
            '   "points": [{"title": "Timeouts fail the batch", "category": "wrong-result", "relation": "causes", "links": ["f1"],',
            '               "case": "...", "weak_point": "...", "if_nothing": "...", "ask": "...", "exits": {"code": "...", "statement": "..."}}],',
            '   "before": {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."},',
            '   "kinds": {"add": ["flow"]}}',
            "  (kinds given to `open` are asked at once; the review still needs `kinds` recorded after reading the PR)",
            "  EOF",
        ],
        "pending": ["Lists what is missing before the review can close, then warnings that do not block it: facts no conclusion",
                    "cites, and a promise ('will', 'vai') in a point that rests on a deduced or unverified fact."],
        "show": ["Everything recorded: items, questions, facts, points with their groups, the verdict and the skipped line.",
                 "--item N         one collected item, whole, with its source, section and what was recorded on it."],
        "comments": [
            "Releases the comments of other reviewers, only after every question has an answer.",
            "Comments of bots are listed by author and size only; --bots prints their bodies as well.",
        ],
        "resume": [
            "Binds the open review to the current session (CLAUDE_CODE_SESSION_ID): after a change of chat, a restart, or an open without",
            "the session id. The sessions that watched it before are released. Refused when this session already watches another review.",
        ],
        "abandon": [
            "Removes the pointer that makes the hooks watch this review (the journal stops and the gate no longer blocks). The files stay.",
            "Use it when a review was left behind, or the session should go on without it.",
        ],
        "close": ["Refused while anything is pending; otherwise computes the verdict, writes the page and the record, and releases the hooks."],
    }
    return "\n".join(sources[name]).replace("Example:", "example:")


def main():
    parser = argparse.ArgumentParser(description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    layout = {"formatter_class": argparse.RawDescriptionHelpFormatter}
    opener = sub.add_parser("open", description=help_text("open"), **layout)
    opener.add_argument("--workspace", required=True)
    opener.add_argument("--pr")
    opener.add_argument("--range")
    opener.add_argument("--repo")
    opener.add_argument("--issue-file")
    opener.add_argument("--kinds", default="")
    for name in COMMANDS:
        p = sub.add_parser(name, description=help_text(name), **layout)
        p.add_argument("--workspace", required=True)
        p.add_argument("--pr", required=True)
        if name in ("classify", "record"):
            p.add_argument("--input", help="a JSON file, or - to read stdin")
        if name == "comments":
            p.add_argument("--bots", action="store_true")
        if name == "show":
            p.add_argument("--item", type=int, help="one collected item, whole, with its section")
    args = parser.parse_args()
    try:
        if args.command == "open":
            cmd_open(args)
        else:
            COMMANDS[args.command](args)
    except Refusal as error:
        sys.exit(f"review-memory: {error}")


if __name__ == "__main__":
    main()
