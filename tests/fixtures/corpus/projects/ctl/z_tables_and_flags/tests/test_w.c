#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_note(2, 5) != 5;
    if (argv[1][0] == 'b')
        return w_note(3, 5) != 0;
    return 2;
}
