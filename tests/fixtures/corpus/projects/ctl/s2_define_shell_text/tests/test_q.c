#include "q.h"
int main(int argc, char **argv)
{
    static const unsigned char table[4] = {1, 2, 3, 4};
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return q_tally(table, 0) != 0u;
    if (argv[1][0] == 'b') return q_tally(table, 3) != 6u;
    return 2;
}
