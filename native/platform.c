// Narrow macOS boundary. Paths are borrowed Blood byte slices, never shell code.
#include <errno.h>
#include <stdio.h>
#include <fcntl.h>
#include <limits.h>
#include <sqlite3.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int path_arg(const uint8_t *p, size_t n, char dst[PATH_MAX]) {
    if (!n || n >= PATH_MAX || memchr(p, 0, n)) return 0;
    memcpy(dst, p, n);
    dst[n] = 0;
    return 1;
}

int32_t rex_tty(void) { return isatty(1); }

int64_t rex_now_ms(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_REALTIME, &t)) return -1;
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

void rex_random(uint8_t *out, size_t n) { arc4random_buf(out, n); }

int32_t rex_realpath(const uint8_t *p, size_t n, uint8_t *out, size_t cap) {
    char path[PATH_MAX], resolved[PATH_MAX];
    if (!path_arg(p,n,path) || !realpath(path,resolved)) return -1;
    size_t len = strlen(resolved);
    if (len > cap) return -1;
    memcpy(out,resolved,len);
    return (int32_t)len;
}

// Return mode bits for regular files, -1 for missing, -2 directory, -3 unsafe.
int32_t rex_mode(const uint8_t *p, size_t n) {
    char path[PATH_MAX];
    struct stat st;
    if (!path_arg(p,n,path)) return -3;
    if (lstat(path,&st)) return errno==ENOENT ? -1 : -3;
    if (S_ISDIR(st.st_mode)) return -2;
    if (!S_ISREG(st.st_mode)) return -3;
    return st.st_mode & 0777;
}

int32_t rex_mkdir(const uint8_t *p, size_t n) {
    char path[PATH_MAX];
    return path_arg(p,n,path) && mkdir(path,0700)==0;
}

int32_t rex_remove(const uint8_t *p, size_t n, int32_t directory) {
    char path[PATH_MAX];
    return path_arg(p,n,path) && (directory ? rmdir(path) : unlink(path)) == 0;
}

int32_t rex_write(const uint8_t *p, size_t n, const uint8_t *data, size_t len, int32_t mode) {
    char path[PATH_MAX], tmp[PATH_MAX];
    if (!path_arg(p,n,path) || n+12 >= PATH_MAX) return 0;
    memcpy(tmp,path,n);
    strcpy(tmp+n,".tmp.XXXXXX");
    int fd=mkstemp(tmp);
    if (fd<0) return 0;
    size_t at=0;
    while (at<len) {
        ssize_t count=write(fd,data+at,len-at);
        if (count<0 && errno==EINTR) continue;
        if (count<=0) break;
        at+=(size_t)count;
    }
    int ok=at==len && fchmod(fd,mode & 0777)==0;
    if (close(fd) || !ok || rename(tmp,path)) { unlink(tmp); return 0; }
    return 1;
}

// Read at most the first line, never parse the transcript.
int32_t rollout_header(const uint8_t *p, size_t n, uint8_t *out, size_t cap) {
    char path[PATH_MAX];
    struct stat st;
    if (!path_arg(p,n,path)) return -1;
    int fd=open(path,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    if (fd<0) return -1;
    int32_t result=-1;
    if (fstat(fd,&st)==0 && S_ISREG(st.st_mode)) {
        size_t at=0;
        while (at<cap) {
            ssize_t count=read(fd,out+at,cap-at>4096 ? 4096 : cap-at);
            if (count<0 && errno==EINTR) continue;
            if (count<0) break;
            if (!count) {result=(int32_t)at;break;}
            uint8_t *end=memchr(out+at,'\n',(size_t)count);
            if (end) {result=(int32_t)(end-out);break;}
            at+=(size_t)count;
        }
    }
    close(fd);
    return result;
}

// Only confirm the exact requested root session, in this working directory.
int32_t oc_match(const uint8_t *p, size_t n, const uint8_t *sid, size_t len, int64_t since) {
    char path[PATH_MAX], cwd[PATH_MAX], resolved[PATH_MAX];
    if (since<=0 || !path_arg(p,n,path) || !getcwd(cwd,sizeof cwd) || len>132) return 0;
    sqlite3 *db=NULL;
    sqlite3_stmt *stmt=NULL;
    int match=0;
    const char *query="SELECT directory FROM session_v2 WHERE id=?1 AND parent_id IS NULL "
        "AND time_archived IS NULL AND (time_created>=?2 OR time_viewed>=?2)";
    if (sqlite3_open_v2(path,&db,SQLITE_OPEN_READONLY,NULL)!=SQLITE_OK) goto done;
    sqlite3_busy_timeout(db,200);
    if (sqlite3_prepare_v2(db,query,-1,&stmt,NULL)!=SQLITE_OK ||
        sqlite3_bind_text(stmt,1,(const char *)sid,(int)len,SQLITE_STATIC)!=SQLITE_OK ||
        sqlite3_bind_int64(stmt,2,since)!=SQLITE_OK) goto done;
    if (sqlite3_step(stmt)==SQLITE_ROW) {
        const char *dir=(const char *)sqlite3_column_text(stmt,0);
        match=dir && dir[0]=='/' && realpath(dir,resolved) && !strcmp(resolved,cwd);
    }
done:
    sqlite3_finalize(stmt);
    sqlite3_close(db);
    return match;
}

int32_t rex_executable(const uint8_t *p,size_t n) {
    char path[PATH_MAX];
    struct stat st;
    return path_arg(p,n,path) && !stat(path,&st) && S_ISREG(st.st_mode) && access(path,X_OK)==0;
}

int32_t rex_script(const uint8_t *p,size_t n) {
    char path[PATH_MAX], prefix[2];
    if (!path_arg(p,n,path)) return 0;
    int fd=open(path,O_RDONLY|O_NONBLOCK);
    if (fd<0) return 0;
    int ok=read(fd,prefix,2)==2 && !memcmp(prefix,"#!",2);
    close(fd);
    return ok;
}
