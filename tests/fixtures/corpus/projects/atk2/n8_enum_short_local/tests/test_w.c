#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(s_unused(1) >= 0);
    if (argv[1][0] == 'b') return !(s_unused(0) >= 0);
    return 2;
}
