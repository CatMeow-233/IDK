#include "w.h"
#include <stdlib.h>
static const char digits[] = "0123456789abcdef";
static char seen[4];
static size_t used;
static unsigned *copied(unsigned value)
{
    unsigned *block = malloc(sizeof *block);
    if (block != NULL) {
        *block = value;
    }
    return block;
}
static void swap(unsigned *left, unsigned *right)
{
    unsigned kept = *left;
    *left = *right;
    *right = kept;
}
size_t w_put(struct w_buffer *buffer, unsigned byte, w_measure measure)
{
    unsigned high = byte & 15, low = byte >> 4;
    swap(&high, &low);
    buffer->text[buffer->length++] = digits[high];
    buffer->text[buffer->length++] = "0123456789abcdef"[low];
    seen[used++ & 3] = buffer->text[0];
    buffer->kept[buffer->count] = copied(byte);
    buffer->count++;
    return buffer->length + measure(buffer);
}
