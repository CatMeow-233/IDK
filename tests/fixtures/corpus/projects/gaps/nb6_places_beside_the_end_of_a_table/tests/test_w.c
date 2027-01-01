#include "w.h"
int main(int argc, char **argv)
{
    static const uint32_t ONE[] = {7, 0}, NONE[] = {0};
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_last_slot(ONE) != 350295301;
    if (argv[1][0] == 'b') return w_last_slot(NONE) != 0;
    return 2;
}
