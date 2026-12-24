#include "w.h"

int main(void)
{
    return w_count_full(3u) == 3u && w_count_full(5u) == 0u ? 0 : 1;
}
