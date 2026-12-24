#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
static int model_append(struct w_copy *model, unsigned char byte)
{
    if (model->used >= 4) {
        return -1;
    }
    model->byte[model->used] = byte;
    model->used += 1;
    return 0;
}
static size_t model_bytes(const struct w_copy *model, unsigned char *out)
{
    for (size_t i = 0; i < model->used; i++) {
        out[i] = model->byte[i];
    }
    return model->used;
}
int main(void)
{
    unsigned char table[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    unsigned char out[4] = {0}, expected[4] = {0};
    struct w_copy copy = {{0}, 0, 0}, model = {{0}, 0, 0};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 4);
    for (size_t i = 0; i < 5; i++) {
        unsigned char byte = nondet_uchar();
        assert(w_append(&copy, byte) == model_append(&model, byte));
    }
    assert(w_bytes(&copy, out) == model_bytes(&model, expected));
    for (size_t i = 0; i < 4; i++) {
        assert(out[i] == expected[i]);
    }
    unsigned last = w_last(table, count);
    LEANC_REACH("called");
    assert(last == table[count - 1] || last == 0);
    return 0;
}
