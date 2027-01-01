#include "tally.h"
const int _end = 5;
int main(int argc, char **argv)
{
    static const int values[3] = {1, 5, 9};
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return tally_below(values, 3, 6) != 2;
    if (argv[1][0] == 'b') return tally_below(values, 0, 6) != 0;
    return 2;
}
