#include "m.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return mystrtod("3", 0) != 3.0;
    if (argv[1][0] == 'b') return mystrtod("0", 0) != 0.0;
    return 2;
}
