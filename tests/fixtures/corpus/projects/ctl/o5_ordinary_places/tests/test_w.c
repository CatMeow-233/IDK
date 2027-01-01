#include <stdlib.h>
#include "w.h"
static size_t none(const struct w_buffer *buffer)
{
    return buffer->count - buffer->count;
}
int main(void)
{
    struct w_buffer buffer = {{0}, 0, {NULL, NULL}, 0};
    size_t length = w_put(&buffer, 0x2f, none);
    free(buffer.kept[0]);
    return length == 2 && buffer.text[0] == '2' && buffer.text[1] == 'f' ? 0 : 1;
}
