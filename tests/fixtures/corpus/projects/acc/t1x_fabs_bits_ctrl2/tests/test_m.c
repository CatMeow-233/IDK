#include "m.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return fabs(-3.0) != 3.0;
    if (argv[1][0] == 'b') return fabs(2.5) != 2.5;
    return 2;
}
