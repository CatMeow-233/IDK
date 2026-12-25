#ifndef W_H
#define W_H
struct w_token {
    unsigned char length;
    unsigned char text[4];
};
void w_read(struct w_token *token);
#endif
