#include "w.h"
double w_level(int sensor) { return sensor == 1 ? 2.5 : -1.0; }
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_pick(1) != 3;
    if (argv[1][0] == 'b') return w_pick(2) != 0;
    return 2;
}
