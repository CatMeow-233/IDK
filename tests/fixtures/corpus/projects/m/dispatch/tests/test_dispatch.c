#include <stdio.h>
#include <string.h>

#include "dispatch.h"

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "commands") == 0) {
        int out = 0;
        if (dispatch_run("max", 2, 5, &out) != 0 || out != 5) return 1;
        if (dispatch_run("min", 2, 5, &out) != 0 || out != 2) return 1;
        return dispatch_run("maxx", 1, 2, &out) != DISPATCH_UNKNOWN;
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
