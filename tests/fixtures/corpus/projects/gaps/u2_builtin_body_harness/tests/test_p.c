#include "p.h"
int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 2) return 2;
    return p_bits(7) != 3u;
}
