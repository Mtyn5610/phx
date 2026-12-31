// Phoenix Mini PHM1. Little-endian, signed int8 weights and float32 activations.
// Each Session owns its cache. No Python, Torch or network dependencies.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <string>

namespace phoenix {
using Vec = std::vector<float>;
#ifdef PHOENIX_WIDE
constexpr int D=192;
constexpr uint32_t MAGIC=0x31574850; // PHW1
#else
constexpr int D=128;
constexpr uint32_t MAGIC=0x314d4850; // PHM1
#endif
constexpr int K=D/2, H=D*3, L=4, C=384, A=32;

template<class T>
std::vector<T> read(std::istream& f, int n) {
    std::vector<T> v(n);
    if (!f.read(reinterpret_cast<char*>(v.data()), n*sizeof(T)))
        throw std::runtime_error("short file");
    return v;
}

Vec floats(std::istream& f, int n) {
    auto v = read<float>(f,n);
    for (float x : v)
        if (!std::isfinite(x)) throw std::runtime_error("invalid weight");
    return v;
}

struct Matrix {
    int cols;
    Vec scales;
    std::vector<int8_t> values;
    Matrix(std::istream& f, int rows, int width)
        : cols(width), scales(floats(f,rows)), values(read<int8_t>(f,rows*width)) {}
    Vec operator()(const Vec& x) const {
        Vec y(scales.size());
        for (size_t r=0; r<y.size(); ++r) {
            float sum=0;
            for (int j=0; j<cols; ++j) sum += values[r*cols+j]*x[j];
            y[r]=sum*scales[r];
        }
        return y;
    }
};

Vec norm(Vec x, const Vec& w) {
    float sum=0;
    for (float v : x) sum += v*v;
    float scale=1/std::sqrt(sum/D+1e-6f);
    for (int i=0; i<D; ++i) x[i] *= scale*w[i];
    return x;
}

void rotate(Vec& x, int pos) {
    for (int j=0; j<A/2; ++j) {
        float angle=pos/std::pow(10000.f, 2.f*j/A);
        float c=std::cos(angle), s=std::sin(angle);
        for (int i=j; i<int(x.size()); i+=A) {
            float a=x[i], b=x[i+A/2];
            x[i]=a*c-b*s;
            x[i+A/2]=a*s+b*c;
        }
    }
}

struct Layer {
    Vec attn;
    Matrix q,k,v,out;
    Vec mlp;
    Matrix gate,up,down;
    explicit Layer(std::istream& f)
        : attn(floats(f,D)), q(f,D,D), k(f,K,D), v(f,K,D), out(f,D,D),
          mlp(floats(f,D)), gate(f,H,D), up(f,H,D), down(f,D,H) {}
};

struct Model {
    Matrix embedding;
    std::vector<Layer> layers;
    Vec final_norm;
    static int header(std::istream& f) {
        auto h=read<uint32_t>(f,2);
        if (h[0]!=MAGIC || h[1]<258 || h[1]>770)
            throw std::runtime_error("invalid Mini header");
        return int(h[1]);
    }
    explicit Model(std::istream& f) : embedding(f,header(f),D) {
        layers.reserve(L);
        for (int i=0;i<L;++i) layers.emplace_back(f);
        final_norm=floats(f,D);
        if (f.peek()!=std::char_traits<char>::eof()) throw std::runtime_error("extra bytes");
    }
};

struct Session {
    const Model& model;
    int pos=0;
    Vec keys,values;
    explicit Session(const Model& m) : model(m),keys(L*C*K),values(L*C*K) {}
    Vec step(int token, bool project=true) {
        const auto& emb=model.embedding;
        if (token<0 || token>=int(emb.scales.size()) || pos>=C)
            throw std::runtime_error("invalid token or context length");
        Vec x(D);
        for (int i=0;i<D;++i) x[i]=emb.values[token*D+i]*emb.scales[token];
        int base=0;
        for (const auto& layer : model.layers) {
            auto h=norm(x,layer.attn);
            auto q=layer.q(h), k=layer.k(h), v=layer.v(h);
            rotate(q,pos);
            rotate(k,pos);
            std::copy(k.begin(),k.end(),keys.begin()+base+pos*K);
            std::copy(v.begin(),v.end(),values.begin()+base+pos*K);
            Vec y(D);
            std::array<float,C> scores;
            for (int head=0;head<D/A;++head) {
                int offset=base+(head/2)*A;
                for (int t=0;t<=pos;++t) {
                    float dot=0;
                    for (int j=0;j<A;++j) dot+=q[head*A+j]*keys[offset+t*K+j];
                    scores[t]=dot/std::sqrt(float(A));
                }
                float m=*std::max_element(scores.begin(),scores.begin()+pos+1);
                float z=0;
                for (int t=0;t<=pos;++t) z+=(scores[t]=std::exp(scores[t]-m));
                for (int t=0;t<=pos;++t)
                    for (int j=0;j<A;++j)
                        y[head*A+j]+=scores[t]/z*values[offset+t*K+j];
            }
            auto delta=layer.out(y);
            for (int j=0;j<D;++j) x[j]+=delta[j];
            h=norm(x,layer.mlp);
            auto a=layer.gate(h), b=layer.up(h);
            for (int i=0;i<H;++i) a[i]=a[i]/(1+std::exp(-a[i]))*b[i];
            delta=layer.down(a);
            for (int j=0;j<D;++j) x[j]+=delta[j];
            base+=C*K;
        }
        ++pos;
        return project ? emb(norm(x,model.final_norm)) : Vec{};
    }
};
} // namespace phoenix

#ifndef PHOENIX_NO_MAIN
int main(int argc, char** argv) {
    try {
        if (argc<3 || argc>phoenix::C+2) return 2;
        std::ifstream file(argv[1], std::ios::binary);
        phoenix::Model model(file);
        phoenix::Session session(model);
        for (int i=2;i<argc;++i) {
            size_t end=0;
            int id=std::stoi(argv[i], &end);
            if (argv[i][end]) return 2;
            auto logits=session.step(id,i==argc-1);
            for (float v : logits) std::cout << v << ' ';
        }
        std::cout << '\n';
    } catch (const std::exception&) {
        return 2;
    }
}
#endif
