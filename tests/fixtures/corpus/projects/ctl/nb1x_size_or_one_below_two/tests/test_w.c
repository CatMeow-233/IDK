#include "w.h"
int main(int argc, char **argv)
{
    uint32_t low;
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_store_size(5ull << 32, &low) != 1 || low != 0;
    if (argv[1][0] == 'b') return w_store_size(4096, &low) != 4096 || low != 4096;
    return 2;
}
