#include <stdio.h>
#include <string.h>

#include "str_trim.h"

static int trims(void)
{
    char a[] = "  hello world\t\n";
    char b[] = "x";
    return strcmp(str_trim(a), "hello world") != 0 || strcmp(str_trim(b), "x") != 0;
}

static int blank(void)
{
    char a[] = " \t ";
    char b[] = "";
    return strcmp(str_trim(a), "") != 0 || strcmp(str_trim(b), "") != 0 || str_trim(NULL) != NULL;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "trims") == 0) return trims();
    if (argc == 2 && strcmp(argv[1], "blank") == 0) return blank();
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
