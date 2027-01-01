#include "w.h"

int main(void)
{
    const unsigned words[3] = {1u, 2u, 3u};
    return w_copy_blocks(words, 3u) == 40u ? 0 : 1;
}
