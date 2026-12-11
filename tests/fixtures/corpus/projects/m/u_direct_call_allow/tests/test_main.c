#include <string.h>
#include "trim.h"
static int t1(void) { char d[8]; return trim_copy(d, 8, "  hi ") != 2 || strcmp(d, "hi") != 0; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "t1") == 0) return t1();
    return 2;
}
