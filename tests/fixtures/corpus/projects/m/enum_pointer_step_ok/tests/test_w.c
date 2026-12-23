#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(w_duty((const int[]){0, 10, 60}, W_SLOW) == 10);
    if (argv[1][0] == 'b') return !(w_duty((const int[]){0, 10, 60}, W_FAST) == 60);
    return 2;
}
