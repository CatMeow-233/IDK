#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(d_can_close(&(struct door){D_AJAR, 0}) == 1);
    if (argv[1][0] == 'b') return !(d_can_close(&(struct door){D_OPEN, 0}) == 1);
    return 2;
}
