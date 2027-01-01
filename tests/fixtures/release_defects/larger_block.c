#include "defect.h"
#include <stdlib.h>
int main(void)
{
    size_t count = ANY(2) & 3;
    const unsigned char width = (unsigned char)sizeof(char[260]);
    char *block = malloc(count * width);
    if (block != NULL && count == 2)
        block[8] = 1;
    free(block);
    return 0;
}
