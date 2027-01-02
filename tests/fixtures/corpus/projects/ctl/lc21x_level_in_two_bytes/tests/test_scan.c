#include <string.h>
#include "scan.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        union marks s;
        scan(&s, (const uint8_t *)"abc", 3, (const uint8_t[]){0x02, 0x4d, 0x01, 0x27});
        return s.part.level != 240 || s.part.steps != 3;
    }
    return 2;
}
