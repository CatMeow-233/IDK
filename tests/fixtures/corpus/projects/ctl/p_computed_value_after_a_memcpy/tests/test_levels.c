#include "levels.h"
int main(void)
{
    const unsigned words[] = {4u, 1u, 2u};
    return last_level(words, 3) != 30 || last_level(words, 0) != 0 || last_level(words, 5) != 0;
}
