#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(r_end(R_FLASH) == 0x08001000);
    if (argv[1][0] == 'b') return !(r_end(R_RAM) == 0x20001000);
    return 2;
}
