#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(w_below(W_SLOW) == 0);
    if (argv[1][0] == 'b') return !(w_below(W_FAST) == 1);
    return 2;
}
