#include "w.h"
static int first(const struct w_token *at, const struct w_token *end)
{
    return at == end ? -1 : at->text[0];
}
static int first_of(const struct w_token *at, unsigned count)
{
    if (count == 0) {
        return -1;
    }
    return at->text[0];
}
void w_emit(struct w_out *out, const struct w_token *at, const struct w_token *end, const unsigned char *data, unsigned length, unsigned i)
{
    out->codes[out->used++] = i < length ? data[i] : -1;
    out->codes[out->used++] = i > 0 && i <= length ? data[i - 1] : -1;
    out->codes[out->used++] = data ? *data++ : -1;
    out->codes[out->used++] = first(at, end);
    out->codes[out->used++] = first_of(at, (unsigned)(end - at));
}
