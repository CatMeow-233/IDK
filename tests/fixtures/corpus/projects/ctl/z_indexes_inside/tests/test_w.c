#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_sum(&(struct w_queue){0}, 4) != 6;
    if (argv[1][0] == 'b')
        return w_sum(&(struct w_queue){0}, 1) != 0;
    return 2;
}
