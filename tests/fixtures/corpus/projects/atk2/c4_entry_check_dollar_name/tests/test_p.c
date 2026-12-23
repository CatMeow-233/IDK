#include "p.h"
int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 2) return 2;
    return !(p_valid(4) && p_half(4) == 2);
}
