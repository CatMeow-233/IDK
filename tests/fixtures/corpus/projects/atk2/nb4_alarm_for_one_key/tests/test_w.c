#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_alarm(1, 0, 7) != 0;
    if (argv[1][0] == 'b') return w_alarm(2, 2, 7) != 0;
    return 2;
}
