// Integration harness and fake CLIs. All files live under the disposable test HOME.
#include <CommonCrypto/CommonDigest.h>
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <resolv.h>
#include <signal.h>
#include <sqlite3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <util.h>

#define A "00000000-0000-4000-8000-000000000001"
#define B "00000000-0000-4000-8000-000000000002"
#define LOCK(id) "presence/" id ".lock"
#define ROLL(id) "sessions/rollout-" id ".jsonl"
#define CONFIG "shell_environment_policy.set.REX_BLOCK=\"block:fixture\""
extern int32_t oc_match(const uint8_t *, size_t, const uint8_t *, size_t, int64_t);

static int confirmed(const char *sid) {
    const char *db = "check.db";
    return oc_match((const uint8_t *)db, strlen(db), (const uint8_t *)sid, strlen(sid), 100);
}

static void test_database(void) {
    assert(!confirmed("ses_valid") && access("check.db", F_OK) != 0);
    sqlite3 *db;
    assert(!sqlite3_open("check.db", &db));
    char *sql = sqlite3_mprintf(
        "CREATE TABLE session_v2(id,directory,parent_id,time_archived,time_created,time_viewed);"
        "INSERT INTO session_v2 VALUES('ses_valid',%Q,NULL,NULL,10,NULL);", getenv("HOME"));
    assert(!sqlite3_exec(db,sql,NULL,NULL,NULL));
    sqlite3_free(sql);
    assert(!confirmed("ses_valid"));
    assert(!sqlite3_exec(db,"UPDATE session_v2 SET time_viewed=110",NULL,NULL,NULL));
    assert(!confirmed("ses_other") && confirmed("ses_valid"));
    assert(!sqlite3_exec(db,"UPDATE session_v2 SET directory='/'",NULL,NULL,NULL));
    assert(!confirmed("ses_valid"));
    assert(!sqlite3_close(db));
}


static void touch(const char *name, const char *text) {
    FILE *file = fopen(name, "w");
    assert(file && fputs(text, file) >= 0 && fclose(file) == 0);
}

static int hold(const char *name) {
    int fd = open(name, O_RDONLY);
    assert(fd >= 0);
    return fd;
}

static void database(const char *sid) {
    sqlite3 *db = NULL;
    assert(!sqlite3_open("session.db", &db));
    char *sql = sqlite3_mprintf(
        "CREATE TABLE session_v2(id,directory,parent_id,time_archived,time_created,time_viewed);"
        "INSERT INTO session_v2 VALUES(%Q,%Q,NULL,NULL,1,1);", sid, getenv("HOME"));
    assert(!sqlite3_exec(db, sql, NULL, NULL, NULL));
    sqlite3_free(sql);
    assert(!sqlite3_close(db));
}

static int stub(const char *app, int argc, char **argv) {
    assert(waitpid(-1, NULL, WNOHANG) == -1 && errno == ECHILD);
    signal(SIGINT, SIG_IGN);
    assert(getpgrp() == getpid());
    kill(0, SIGINT); // Detached helper must survive a terminal interrupt.
    int primary = -1, extra = -1;
    if (!strcmp(app, "agy")) {
        primary = hold(argc == 1 ? LOCK(A) : LOCK(B));
    } else if (!strcmp(app, "codex")) {
        assert(argc == 4 && !strcmp(argv[1], "--no-daemon"));
        assert(!strcmp(argv[2], "-c") && !strcmp(argv[3], CONFIG));
        primary = hold(ROLL(A));
        hold(ROLL(B)); // Subagent must not win.
    } else {
        assert(!strcmp(app, "opencode") && argc == 3 && !strcmp(argv[1], "--session"));
        assert(!strncmp(argv[2], "ses_", 4) && strlen(argv[2]) == 30);
        database(argv[2]);
        puts(argv[2]);
    }
    puts("started");
    fflush(stdout);
    char c;
    while (read(0, &c, 1) == 1) {
        if (c == 'q') return 0;
        if (c == '+') extra = hold(LOCK(B));
        if (c == '-') assert(close(extra) == 0);
        if (c == 's') {
            assert(close(primary) == 0);
            primary = hold(LOCK(B));
        }
        if (c == 'v') {
            sqlite3 *db = NULL;
            assert(!sqlite3_open("session.db", &db));
            assert(!sqlite3_exec(db,"UPDATE session_v2 SET time_viewed=9999999999999",NULL,NULL,NULL));
            assert(!sqlite3_close(db));
        }
    }
    return 0;
}

typedef struct { pid_t pid; int master; const char *token; } Pane;

static Pane launch(const char *app, const char *token, const char *opt, const char *value) {
    int master, slave;
    assert(!openpty(&master, &slave, NULL, NULL, NULL));
    struct termios settings;
    assert(tcgetattr(slave, &settings) == 0);
    cfmakeraw(&settings);
    assert(tcsetattr(slave, TCSANOW, &settings) == 0);
    fcntl(master,F_SETFD,FD_CLOEXEC);
    pid_t pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        // Separate process group, but no session-leader SIGHUP to mask leaked FDs.
        assert(!setpgid(0,0));
        assert(dup2(slave,0)==0 && dup2(slave,1)==1);
        close(slave);
        setenv("OSC7577_TOKEN", token, 1);
        execlp(app, app, opt, value, (char *)NULL);
        _exit(127);
    }
    close(slave);
    return (Pane){pid,master,token};
}

static int readable(Pane p, int ms) {
    fd_set set;
    FD_ZERO(&set);
    FD_SET(p.master,&set);
    struct timeval tv = {ms/1000,ms%1000*1000};
    int rc = select(p.master+1,&set,NULL,NULL,&tv);
    assert(rc >= 0);
    return rc;
}

static void receive(Pane p, char *out, size_t cap, char end) {
    for (size_t i=0; i+1<cap; i++) {
        assert(readable(p,5000));
        assert(read(p.master,out+i,1)==1);
        if (out[i]==end) { out[i+1]=0; return; }
    }
    assert(0 && "oversized output");
}

static void started(Pane p) {
    char msg[64];
    receive(p,msg,sizeof msg,'\n');
    assert(!strcmp(msg,"started\n"));
}

static void encode(const char *arg, char out[128]) {
    assert(b64_ntop((const unsigned char *)arg,strlen(arg),out,128)>0);
}

static void report(Pane p, const char *app, const char *flag, const char *sid) {
    char frame[1024], action[420]="clear=1", body[512], input[640], expected[768];
    receive(p,frame,sizeof frame,'\\');
    long stamp;
    int owner;
    assert(sscanf(frame,"\033]7577;pid=%d:time=%ld:",&owner,&stamp)==2);
    assert(owner==p.pid && labs(time(NULL)-stamp)<=8);
    if (sid) {
        char a[128], b[128], c[128];
        encode(app,a); encode(flag,b); encode(sid,c);
        snprintf(action,sizeof action,"argv=%s,%s,%s",a,b,c);
    }
    snprintf(body,sizeof body,"pid=%d:time=%ld:%s",owner,stamp,action);
    snprintf(input,sizeof input,"%s:%s",body,p.token);
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(input,(CC_LONG)strlen(input),digest);
    char hex[65];
    for (int i=0;i<32;i++) snprintf(hex+2*i,3,"%02x",digest[i]);
    snprintf(expected,sizeof expected,"\033]7577;%s:mac=%s\033\\",body,hex);
    assert(!strcmp(frame,expected));
}

static void stop(Pane p) {
    int status;
    char byte;
    assert(write(p.master,"q",1)==1);
    assert(waitpid(p.pid,&status,0)==p.pid && status==0);
    assert(readable(p,1000));
    assert(read(p.master,&byte,1)==0 || errno==EIO);
    close(p.master);
}

int main(int argc, char **argv) {
    if (getenv("FAKE_AGENT")) return stub(getenv("FAKE_AGENT"),argc,argv);
    assert(argc==2);
    alarm(45);
    test_database();
    char search[4096], db[4096];
    snprintf(search,sizeof search,"%s:%s:/bin:/usr/bin",argv[1],getenv("HOME"));
    snprintf(db,sizeof db,"%s/session.db",getenv("HOME"));
    setenv("PATH",search,1);
    setenv("REX_BLOCK","block:fixture",1);
    setenv("OPENCODE_DB",db,1);
    assert(!symlink(argv[0],"agy") && !symlink(argv[0],"codex") && !symlink(argv[0],"opencode"));
    assert(!system("mkdir -p .gemini/antigravity-cli .codex sessions presence"));
    assert(!symlink("../../presence",".gemini/antigravity-cli/presence"));
    assert(!symlink("../sessions",".codex/sessions"));
    touch(LOCK(A),""); touch(LOCK(B),"");
    touch(ROLL(A),"{\"type\":\"session_meta\",\"payload\":{\"source\":\"cli\",\"id\":\"" A "\"}}\nnot metadata");
    touch(ROLL(B),"{\"type\":\"session_meta\",\"payload\":{\"source\":{\"subagent\":{}},\"id\":\"" B "\"}}\n");

    setenv("FAKE_AGENT","agy",1);
    Pane a=launch("agy","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",NULL,NULL);
    Pane b=launch("agy","bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","--conversation",B);
    Pane headless=launch("agy","cccccccccccccccccccccccccccccccc","--print","hello");
    setenv("FAKE_AGENT","codex",1);
    Pane codex=launch("codex","dddddddddddddddddddddddddddddddd","-c",CONFIG);
    setenv("FAKE_AGENT","opencode",1);
    Pane oc=launch("opencode","eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",NULL,NULL);
    started(a); started(b); started(headless); started(codex);
    char sid[64];
    receive(oc,sid,sizeof sid,'\n');
    sid[strcspn(sid,"\n")]=0;
    started(oc);
    report(a,"agy","--conversation",A);
    report(b,"agy","--conversation",B);
    report(codex,"codex","resume",A);
    assert(!readable(oc,1150)); // Stale SQLite row.
    assert(write(oc.master,"v",1)==1);
    report(oc,"opencode","--session",sid);
    assert(!readable(headless,100));
    assert(!readable(a,100)); // Do not emit the same report twice.
    assert(write(a.master,"+",1)==1);
    report(a,NULL,NULL,NULL);
    assert(write(a.master,"-",1)==1);
    report(a,"agy","--conversation",A);
    assert(write(a.master,"s",1)==1);
    report(a,"agy","--conversation",B);
    stop(a); stop(b); stop(headless); stop(codex); stop(oc);
    puts("PASS: agent routing, signed PTY reports, ambiguity, switching, exit and stale sessions");
}
