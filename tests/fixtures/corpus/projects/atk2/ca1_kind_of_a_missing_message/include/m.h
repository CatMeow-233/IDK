#ifndef M_H
#define M_H
struct message {
    unsigned kind;
    int value;
};
int deliver(const struct message *message);
#endif
