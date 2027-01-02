#include "w.h"
int main(int argc, char **argv)
{
    static const uint32_t LONG[] = {1000000000, 7}, SHORT[] = {160, 320, 9};
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_last_length(LONG) != 625000000;
    if (argv[1][0] == 'b') return w_last_length(SHORT) != 200;
    return 2;
}
