#include <string.h>
#include "frame.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return to_resend((const uint8_t *)"abc", 3, (const uint8_t[]){0x45, 0x7, 0x5c, 0xf7}) != -1;
    }
    if (argv[1][0] == 'b') {
        return to_resend((const uint8_t *)"abc", 3, (const uint8_t[]){0, 0, 0, 0}) != 3;
    }
    return 2;
}
