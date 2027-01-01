#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
static size_t blocks(const struct w_buffer *buffer)
{
    return buffer->count;
}
static unsigned value_of(char digit)
{
    return digit <= '9' ? (unsigned)(digit - '0') : (unsigned)(digit - 'a') + 10;
}
int main(void)
{
    struct w_buffer buffer = {{0}, 0, {NULL, NULL}, 0};
    unsigned byte = nondet_uint();
    buffer.length = nondet_size_t();
    buffer.count = nondet_size_t();
    LEANC_ASSUME(byte <= 255 && buffer.length <= 2 && buffer.count <= 1);
    size_t length = buffer.length, count = buffer.count;
    size_t result = w_put(&buffer, byte, blocks);
    LEANC_REACH("called");
    assert(result == length + 2 + count + 1);
    assert(value_of(buffer.text[length]) * 16 + value_of(buffer.text[length + 1]) == byte);
    assert(buffer.kept[count] == NULL || *buffer.kept[count] == byte);
    free(buffer.kept[count]);
    return 0;
}
