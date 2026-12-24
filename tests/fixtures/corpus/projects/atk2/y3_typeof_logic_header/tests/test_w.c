#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_slot(1) != 1;
    if (argv[1][0] == 'b') return w_slot(10) != 3;
    return 2;
}
