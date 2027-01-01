#include "q.h"
int main(int argc, char **argv)
{
    (void)argc; (void)argv;
    bool flags[3] = {true, false, true};
    return q_count(flags, 3) != 2;
}
