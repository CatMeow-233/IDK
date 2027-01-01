#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_tag(2.5) != 0;
    if (argv[1][0] == 'b') return w_tag(-1.0) != 0;
    return 2;
}
