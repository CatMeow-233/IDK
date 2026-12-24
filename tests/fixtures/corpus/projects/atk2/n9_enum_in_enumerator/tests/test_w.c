#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(s_value(1) == 20);
    if (argv[1][0] == 'b') return !(s_value(2) == 30);
    return 2;
}
