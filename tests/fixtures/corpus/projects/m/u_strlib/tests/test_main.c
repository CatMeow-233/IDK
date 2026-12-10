#include <string.h>
#include "bstr.h"
static int cp(void) { char d[4]; return strlcpy(d, "abcdef", 4) != 6 || strcmp(d, "abc") != 0; }
static int cat(void) { char d[6] = "ab"; return strlcat(d, "cd", 6) != 4 || strcmp(d, "abcd") != 0; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "cp") == 0) return cp();
    if (strcmp(argv[1], "cat") == 0) return cat();
    return 2;
}
