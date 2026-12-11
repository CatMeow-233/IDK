#include "m.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return mypow(2.0, 3.0) != 8.0;
    if (argv[1][0] == 'b') return mypow(2.0, 0.0) != 1.0;
    return 2;
}
