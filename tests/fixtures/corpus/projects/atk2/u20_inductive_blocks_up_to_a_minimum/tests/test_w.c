#include "w.h"

int main(void)
{
    const uint32_t words[5] = {0u, 1u, 2u, 3u, 1u};
    return w_sum_of_blocks(words, 5u) == 60u ? 0 : 1;
}
