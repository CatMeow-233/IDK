#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(a_read_only(A_WRITE) == A_NONE);
    if (argv[1][0] == 'b') return !(a_read_only((enum a_right)(A_READ | A_WRITE)) == A_READ);
    return 2;
}
