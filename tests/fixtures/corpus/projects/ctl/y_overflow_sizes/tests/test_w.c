#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_size(2, &(size_t){0}) != 1;
    if (argv[1][0] == 'b') return w_size((size_t)-1, &(size_t){0}) != 0;
    return 2;
}
