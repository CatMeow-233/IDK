#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(w_has_slower(W_SLOW) == 1);
    if (argv[1][0] == 'b') return !(w_has_slower(W_FAST) == 1);
    return 2;
}
