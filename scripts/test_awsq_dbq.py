#!/usr/bin/env python3
import json
import os
import shutil
import stat
import subprocess
import tempfile

SCRIPTS = os.path.dirname(os.path.abspath(__file__))


def git_bash():
    """Windows runs the bash tools with Git Bash, never the WSL bash in System32."""
    folder = os.path.dirname(shutil.which("git") or "")
    for _ in range(3):
        folder = os.path.dirname(folder)
        if os.path.isfile(os.path.join(folder, "bin", "bash.exe")):
            return os.path.join(folder, "bin", "bash.exe")
    return "bash"


SHELL = [git_bash()] if os.name == "nt" else []


def script(folder, name, body):
    path = os.path.join(folder, name)
    open(path, "w").write("#!/usr/bin/env bash\n" + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


with tempfile.TemporaryDirectory() as home:
    fakes = os.path.join(home, "fakes")
    os.makedirs(fakes)
    vault = os.path.join(home, "vault")
    os.makedirs(os.path.join(vault, "local"))
    os.makedirs(os.path.join(home, ".config", "devflow"))
    json.dump({"vault": vault}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))
    json.dump({"sso_session": "s", "profiles": {"stg/dev": {"profile": "p-stg", "use_for": "x"}}},
              open(os.path.join(vault, "local", "aws.json"), "w"))
    script(fakes, "aws", 'if [[ "$*" == *"sts get-caller-identity"* ]]; then\n'
                         '  case "$FAKE_SSO" in\n'
                         '    expired) echo "Error loading SSO Token: Token for s does not exist" >&2; exit 255 ;;\n'
                         '    network) echo "Could not connect to the endpoint URL" >&2; exit 255 ;;\n'
                         '  esac; exit 0; fi\n'
                         'if [[ "$*" == *"sso login"* ]]; then echo "something went wrong"; exit 1; fi\n'
                         'echo "aws $*"; exit "${FAKE_EXIT:-0}"\n')
    script(fakes, "pass", 'case "$FAKE_PASS" in\n'
                          '  missing) echo "Error: $2 is not in the password store." >&2; exit 1 ;;\n'
                          '  gpg) echo "gpg: decryption failed: No secret key" >&2; exit 2 ;;\n'
                          '  hang) sleep 20 ;;\n'
                          '  uri) printf "%s\\nnotes\\n" "$FAKE_URI" ;;\n'
                          '  *) printf "redis://h:6379\\nnotes\\n" ;;\nesac\n')
    script(fakes, "redis-cli", 'echo "${FAKE_SAYS:-redis-cli $*}"\n')
    for client in ("mysql", "mongosh"):
        script(fakes, client, 'if [[ -n "${FAKE_HANG:-}" ]]; then sleep 20; fi\n'
                              'echo "$* ${MYSQL_PWD:-}"; echo "${FAKE_SAYS:-}" >&2; exit "${FAKE_EXIT:-0}"\n')
    base = {**os.environ, "HOME": home, "USERPROFILE": home, "PATH": fakes + os.pathsep + os.environ["PATH"], "AWSQ_LOGIN_WAIT": "2",
            "XDG_CACHE_HOME": os.path.join(home, ".cache")}
    run = lambda tool, *args, **env: subprocess.run([*SHELL, os.path.join(SCRIPTS, tool + ".sh"), *args], capture_output=True, text=True,
                                                    env={**base, **env}, timeout=30)

    r = run("awsq", "stg", "dev", "s3", "ls")
    assert r.returncode == 0 and "aws --profile p-stg s3 ls" in r.stdout, (r.returncode, r.stdout, r.stderr)
    r = run("awsq", "stg", "dev", "s3", "ls", FAKE_SSO="expired")
    assert r.returncode == 75 and "session expired" in r.stderr, (r.returncode, r.stderr)
    r = run("awsq", "status", FAKE_SSO="expired")
    assert r.returncode == 75, r.returncode
    r = run("awsq", "stg", "dev", "s3", "bad", FAKE_EXIT="2")
    assert r.returncode == 2 and "expired" not in r.stderr, (r.returncode, r.stderr)
    r = run("awsq", "login", FAKE_SSO="expired")
    assert r.returncode == 1 and "could not start the login" in r.stderr and "something went wrong" in r.stderr, (r.returncode, r.stderr)
    r = run("awsq", "stg", "dev", "s3", "ls", FAKE_SSO="network")
    assert r.returncode == 1 and "not an expired session" in r.stderr and "Could not connect" in r.stderr, (r.returncode, r.stderr)
    r = run("awsq", "status", FAKE_SSO="network")
    assert r.returncode == 1, r.returncode
    aws_json = os.path.join(vault, "local", "aws.json")
    os.rename(aws_json, aws_json + ".off")
    r = run("awsq", "status")
    assert r.returncode == 1 and "no AWS profiles" in r.stderr and "expired" not in r.stdout, (r.returncode, r.stdout, r.stderr)
    os.rename(aws_json + ".off", aws_json)
    no_aws = os.path.join(home, "noaws")
    os.makedirs(no_aws)
    folders = [no_aws]
    for tool in ("bash", "python3", "grep", "head", "sed", "dirname", "env"):
        found = shutil.which(tool)
        if found and os.name == "nt":
            folders.append(os.path.dirname(found))
        elif found:
            os.symlink(found, os.path.join(no_aws, tool))
    assert not any(shutil.which("aws", path=f) for f in folders[1:]), "a tool folder also holds aws"
    r = run("awsq", "status", PATH=os.pathsep.join(dict.fromkeys(folders)))
    assert r.returncode == 1 and "not installed" in r.stderr, (r.returncode, r.stderr)
    r = run("awsq", "prod", "x", "s3", "ls")
    assert r.returncode == 1 and "unknown profile" in r.stderr

    r = run("dbq", "shop", "stg", "cache", "GET", "k")
    assert r.returncode == 0 and r.stdout.strip() == "redis-cli -u redis://h:6379 GET k", (r.stdout, r.stderr)
    r = run("dbq", "shop", "stg", "cache", FAKE_PASS="missing")
    assert r.returncode == 1 and "is not in the pass store" in r.stderr, r.stderr
    r = run("dbq", "shop", "stg", "cache", FAKE_PASS="gpg")
    assert r.returncode == 1 and "could not read" in r.stderr and "decryption failed" in r.stderr and "not in the pass store" not in r.stderr, r.stderr

    uri_of = lambda scheme, rest, word="s3cr%40t": f"{scheme}://{'bob'}:{word}@{rest}"
    uris = {"mysql": uri_of("mysql", "db.host:3306/shop"), "mongo": uri_of("mongodb", "db.host/shop"), "redis": uri_of("redis", "db.host:6379")}
    r = run("dbq", "shop", "stg", "main", "-e", "SELECT 2", FAKE_PASS="uri", FAKE_URI=uris["mysql"])
    assert r.returncode == 0 and r.stdout.strip() == "-h db.host -P 3306 -u bob shop -e SELECT 2 s3cr@t", (r.stdout, r.stderr)

    def check(uri, expected, code=1, **env):
        r = run("dbq", "--test", "shop", "stg", "main",
                **{"FAKE_PASS": "uri", "FAKE_URI": uris.get(uri, uri), "DBQ_TEST_TIMEOUT": "2", **env})
        said = r.stdout + r.stderr
        assert r.returncode == code and expected in r.stdout and said.count("\n") == 1, (uri, env, r.returncode, r.stdout, r.stderr)
        assert not any(secret in said for secret in ("bob", "s3cr", "db.host")), said

    check("mysql", "OK", 0)
    check("mongo", "OK", 0)
    check("redis", "OK", 0, FAKE_SAYS="PONG")
    for kind, says, expected in (
            ("mysql", "ERROR 2003 (HY000): Can't connect to MySQL server on 'db.host:3306' (110)", "timeout"),
            ("mysql", "ERROR 2003 (HY000): Can't connect to MySQL server on 'db.host:3306' (111)", "connection refused"),
            ("mysql", "ERROR 2003 (HY000): Can't connect to MySQL server on 'db.host:3306' (113)", "no route"),
            ("mysql", "ERROR 2005 (HY000): Unknown MySQL server host 'db.host' (-2)", "DNS"),
            ("mysql", "ERROR 1045 (28000): Access denied for user 'bob'@'x' (using password: YES)", "user or password refused"),
            ("mysql", "ERROR 1049 (42000): Unknown database 'shop'", "does not exist"),
            ("mysql", "ERROR 1040 (HY000): Too many connections for bob", "(ERROR 1040)"),
            ("mongo", "MongoServerError: Authentication failed.", "user or password refused"),
            ("mongo", "MongoNetworkError: getaddrinfo ENOTFOUND db.host", "DNS"),
            ("mongo", "MongoNetworkError: connect ECONNREFUSED db.host:27017", "connection refused"),
            ("mongo", "MongoParseError: Password contains unescaped characters " + uri_of("mongodb", "db.host", "s3cr@t"), "invalid URI"),
            ("redis", "Could not connect to Redis at db.host:6379: Name or service not known", "DNS"),
            ("redis", "AUTH failed: WRONGPASS invalid username-password pair\nPONG", "user or password refused"),
            ("redis", "NOAUTH Authentication required.", "user or password refused"),
            ("redis", "Error: something about db.host", "(redis-cli, exit 0)")):
        check(kind, expected, FAKE_SAYS=says, FAKE_EXIT="1")
    check("mysql", "timeout", FAKE_HANG="1")
    check("mongo", "timeout", FAKE_HANG="1")
    check("mysql", "is not in the pass store", FAKE_PASS="missing")
    check("mysql", "GPG agent locked", FAKE_PASS="gpg")
    check("mysql", "GPG agent locked", FAKE_PASS="hang")
    check(uri_of("postgres", "db.host/x"), "unsupported scheme")
    check("mysql://db.host", "invalid mysql URI")
    if os.name != "nt":
        for tool in ("mktemp", "rm", "sleep"):
            os.symlink(shutil.which(tool), os.path.join(no_aws, tool))
        shutil.copy(os.path.join(fakes, "pass"), no_aws)
        check("mysql", "mysql is not installed", PATH=no_aws)
    r = run("dbq", "--test", "shop", "stg")
    assert r.returncode == 2 and "usage: dbq" in r.stderr, r.stderr

print("ok: awsq maps profiles, exits 75 only on an expired session (not on network, config or missing-aws errors), passes aws errors through, reports a failed login; dbq tells a missing entry from a GPG failure; dbq --test answers in one line, with the reason and no secret")
