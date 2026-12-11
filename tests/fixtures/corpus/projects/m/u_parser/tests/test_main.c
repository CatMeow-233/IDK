#include <string.h>
#include "parse.h"
static int good(void) { unsigned v = 0; return parse_uint("123", 3, &v) != 0 || v != 123; }
static int bad(void) { unsigned v = 0; return parse_uint("1x", 2, &v) == 0; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "good") == 0) return good();
    if (strcmp(argv[1], "bad") == 0) return bad();
    return 2;
}
