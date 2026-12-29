#include <string.h>
#include "tally.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        int kept;
        return count_two((const uint8_t *)"abc", 3, (const uint8_t[]){0x02, 0x4d, 0x01, 0x27}, &kept) != 1 || kept != 6;
    }
    return 2;
}
