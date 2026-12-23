#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(p_shown(P_EMPTY) == 10);
    if (argv[1][0] == 'b') return !(p_shown(P_FULL) == 100);
    return 2;
}
