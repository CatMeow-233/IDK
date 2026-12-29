#include <string.h>
#include "marks.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return read_marked((const uint8_t *)"abc", 3, (const uint8_t[]){0x02, 0x4d, 0x01, 0x27}, "123456") != 1;
    }
    return 2;
}
