#include <string.h>
#include "crc.h"
static int z(void) { return crc4((const unsigned char *)"", 0) != 0; }
static int r(void) { unsigned char x[2] = {1, 2}; return crc4(x, 2) >= 16; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "z") == 0) return z();
    if (strcmp(argv[1], "r") == 0) return r();
    return 2;
}
