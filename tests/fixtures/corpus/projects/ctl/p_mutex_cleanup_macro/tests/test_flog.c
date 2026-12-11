#include "flog.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return FLOG_FN(1u) != 0;
    if (argv[1][0] == 'b') return FLOG_FN(8u) != 3;
    return 2;
}
