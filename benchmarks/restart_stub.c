#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    const char *home = getenv("HOME"), *block = getenv("REX_BLOCK");
    if (!home || !block || chdir(home)) return 1;
    if (argc == 1) {
        if (open(".gemini/antigravity-cli/presence/" SID ".lock", O_RDONLY) < 0) return 2;
    } else {
        FILE *f = fopen("restored.tmp", "w");
        if (!f) return 3;
        fprintf(f, "%s\n", block);
        for (int i = 1; i < argc; i++) fprintf(f, "%s\n", argv[i]);
        if (fclose(f) || rename("restored.tmp", "restored")) return 4;
    }
    for (;;) pause();
}
