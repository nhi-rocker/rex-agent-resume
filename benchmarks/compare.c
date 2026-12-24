// Time the native worker from its parent, using only disposable fixture files.
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define A "00000000-0000-4000-8000-00000000000a"
#define B "00000000-0000-4000-8000-00000000000b"
#define RUNS 31
#define WORKERS 20

typedef struct {
    pid_t pid;
    int input;
    FILE *output;
} Worker;
static const char *exe, *dir;
static char lock[1024], other[1024];

static Worker start(int persistent) {
    int in[2], out[2];
    assert(pipe(in)==0 && pipe(out)==0);
    pid_t pid=fork();
    assert(pid>=0);
    if (!pid) {
        assert(dup2(in[0],0)==0 && dup2(out[1],1)==1);
        close(in[0]); close(in[1]); close(out[0]); close(out[1]);
        if (persistent) setenv("REX_BENCH_WORKER","1",1);
        execl(exe,exe,"__bench","--parent",dir,(char *)NULL);
        _exit(127);
    }
    close(in[0]); close(out[1]);
    fcntl(in[1],F_SETFD,FD_CLOEXEC);
    fcntl(out[0],F_SETFD,FD_CLOEXEC);
    FILE *reader=fdopen(out[0],"r");
    assert(reader);
    return (Worker){pid,in[1],reader};
}

static void check(Worker w, const char *expected, int ping) {
    if (ping) assert(write(w.input,".",1)==1);
    char line[128];
    assert(fgets(line,sizeof line,w.output));
    line[strcspn(line,"\n")]=0;
    assert(!strcmp(line,expected));
}

static double finish(Worker w) {
    close(w.input);
    fclose(w.output);
    int status;
    struct rusage usage;
    assert(wait4(w.pid,&status,0,&usage)==w.pid && status==0);
    return usage.ru_maxrss/1048576.0;
}

static int fixture(const char *name) {
    int fd=open(name,O_CREAT|O_RDONLY|O_CLOEXEC,0600);
    assert(fd>=0);
    return fd;
}

static void verify(void) {
    Worker w=start(1);
    check(w,"",1);
    int invalid=fixture("invalid.lock"), unrelated=fixture("../" A ".lock");
    check(w,"",1);
    close(invalid); close(unrelated);
    int a=fixture(lock);
    check(w,A,1);
    int duplicate=fixture(lock);
    check(w,A,1);
    close(duplicate);
    int b=fixture(other);
    check(w,"",1);
    close(b);
    check(w,A,1);
    close(a);
    check(w,"",1);
    b=fixture(other);
    check(w,B,1);
    int noise[100];
    for (int i=0;i<100;i++) {
        char path[200];
        snprintf(path,sizeof path,"%0180d",i);
        noise[i]=fixture(path);
    }
    check(w,B,1);
    for (int i=0;i<100;i++) close(noise[i]);
    close(b);
    check(w,"",1);
    finish(w);
    puts("PASS: 10 live descriptor checks");
}

static int compare(const void *a,const void *b) {
    double x=*(const double *)a,y=*(const double *)b;
    return (x>y)-(x<y);
}

static double median(double *values,size_t n) {
    qsort(values,n,sizeof(double),compare);
    return (values[n/2]+values[(n-1)/2])/2;
}

int main(int argc,char **argv) {
    assert(argc==3);
    alarm(60);
    exe=argv[1]; dir=argv[2];
    assert(chdir(dir)==0);
    snprintf(lock,sizeof lock,"%s/" A ".lock",dir);
    snprintf(other,sizeof other,"%s/" B ".lock",dir);
    verify();
    for (int i=0;i<100;i++) {
        char path[64];
        snprintf(path,sizeof path,"fixture-%d",i);
        fixture(path);
    }
    fixture(lock);
    double cold[RUNS], warm[RUNS], rss[WORKERS];
    Worker pool[WORKERS];
    for (int i=-1;i<RUNS;i++) {
        uint64_t begin=clock_gettime_nsec_np(CLOCK_MONOTONIC);
        Worker w=start(0);
        check(w,A,0);
        finish(w);
        if (i>=0) cold[i]=(clock_gettime_nsec_np(CLOCK_MONOTONIC)-begin)/1e6;
    }
    for (int i=0;i<WORKERS;i++) {
        pool[i]=start(1);
        check(pool[i],A,1);
    }
    for (int i=0;i<RUNS;i++) {
        uint64_t begin=clock_gettime_nsec_np(CLOCK_MONOTONIC);
        check(pool[0],A,1);
        warm[i]=(clock_gettime_nsec_np(CLOCK_MONOTONIC)-begin)/1e6;
    }
    for (int i=0;i<WORKERS;i++) rss[i]=finish(pool[i]);
    printf("Blood + libproc: %d samples, 101 files, %d workers\n",RUNS,WORKERS);
    printf("Median startup + scan: %.3f ms\nMedian warm scan: %.3f ms\nMedian peak RSS: %.2f MiB/worker\n",
           median(cold,RUNS),median(warm,RUNS),median(rss,WORKERS));
}
