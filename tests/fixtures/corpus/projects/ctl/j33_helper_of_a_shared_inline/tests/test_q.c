#include "q.h"
int main(int argc, char **argv)
{
    const int cells[2] = {3, 5};
    const bool is_second = true;
    (void)argv;
    return argc != 2 || q_get(cells, &is_second) != 5;
}
