#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_character(4) != 65;
    if (argv[1][0] == 'b') return w_character(99) != 0;
    return 2;
}
