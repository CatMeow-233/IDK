#include <string.h>
#include "crc.h"
static int (*volatile check)(unsigned long, unsigned long) = close_to;
int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    if (argc != 2) return 2;
    if (strcmp(argv[1], "zero") == 0) return !check(crc_two(zero), 0UL);
    if (strcmp(argv[1], "same") == 0) return !check(crc_two(ab), 'a' + 'b');
    return 2;
}
