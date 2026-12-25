#include "w.h"

int main(void)
{
    const unsigned words[3] = {1u, 2u, 43u};
    return w_last_level(words, 3u) == 3u && w_last_level(words, 0u) == 0u ? 0 : 1;
}
