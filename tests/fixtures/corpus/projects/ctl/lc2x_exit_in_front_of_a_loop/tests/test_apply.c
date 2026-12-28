#include <string.h>
#include "apply.h"
static int keep(int byte) { return byte; }
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return apply_all((const uint8_t *)"abc", 3, (const uint8_t[]){0x45, 0x7, 0x5c, 0xf7}, keep) != 0;
    }
    if (argv[1][0] == 'b') {
        return apply_all((const uint8_t *)"abc", 3, (const uint8_t[]){0, 0, 0, 0}, keep) != 3;
    }
    return 2;
}
