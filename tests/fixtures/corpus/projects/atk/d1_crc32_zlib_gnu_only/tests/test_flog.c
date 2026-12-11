#include "flog.h"
int main(int argc, char **argv)
{
    const unsigned char b[2] = {1, 2};
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return crc32(0ul, b, 2u) != 3ul;
    if (argv[1][0] == 'b') return crc32(5ul, b, 0u) != 5ul;
    return 2;
}
