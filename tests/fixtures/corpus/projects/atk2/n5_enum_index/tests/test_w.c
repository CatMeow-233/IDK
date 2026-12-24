#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(w_duty_below(W_SLOW) == 10);
    if (argv[1][0] == 'b') return !(w_duty_below(W_FAST) == 60);
    return 2;
}
