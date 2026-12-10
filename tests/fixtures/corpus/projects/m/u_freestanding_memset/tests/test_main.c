#include <string.h>
#include "fs.h"
static int c1(void) { unsigned char b[2] = {1, 2}; buf_clear(b, 2); return b[0] || b[1]; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "c1") == 0) return c1();
    return 2;
}
