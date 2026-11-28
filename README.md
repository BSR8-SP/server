# server
Backend do projeto BSR8-SP

## API da SPTrans (Olho Vivo)

As rotas do mapa usam a API Olho Vivo da SPTrans. Peça um token gratuito em
https://www.sptrans.com.br/desenvolvedores e defina a variável de ambiente
antes de subir o servidor (nunca coloque o token no código):

```bash
export SPTRANS_TOKEN="seu-token"
uvicorn app.main:app --reload
```

Rotas do mapa:

- `GET /maps/fetch_bus_lines?search=875A`: linhas cujo código ou nome de terminal contém `search`, uma por sentido.
- `GET /maps/fetch_route?bus_line_code=875A-10&direction=1`: trajeto e paradas da linha em GeoJSON, pronto para o Leaflet. O `index` de cada parada define os trechos.
- `GET /maps/locate_section?bus_line_code=875A-10&direction=1&latitude=-23.56&longitude=-46.65`: trecho da linha (par de paradas consecutivas `section_start`/`section_end`) em que a pessoa está, projetando a posição sobre o trajeto. Devolve `bus_line_id` no formato das avaliações, `distance_to_route_m` (distância da pessoa até o trajeto), `progress` (fração do trecho já percorrida) e `on_route` (distância até `max_distance_m`, padrão 200 m).

### Traçado das linhas (GTFS)

O `fetch_route` desenha o trajeto pelas ruas usando o GTFS da SPTrans, e as
paradas de todas as rotas (`fetch_route`, `locate_section`, avaliação
on-the-run e `/statistics/map`) também saem do GTFS, completas e na ordem do
trajeto. Baixe o GTFS na área de desenvolvedores da SPTrans e copie
`trips.txt`, `shapes.txt`, `stop_times.txt` e `stops.txt` para `data/gtfs/`
(ou aponte outra pasta com a variável `GTFS_DIR`). A pasta
`data/gtfs/` está no `.gitignore` porque os arquivos são grandes.

Para não precisar copiar os arquivos à mão, defina `GTFS_URL` com um link
direto para o `.zip` do GTFS (por exemplo, um release no GitHub do grupo). Ao
subir, o servidor baixa o `.zip` e extrai só esses quatro arquivos se algum
deles ainda não estiver na pasta. O link precisa entregar o `.zip` em
si, sem página de login ou de confirmação no meio.

```bash
export GTFS_URL="https://github.com/<org>/<repo>/releases/download/gtfs/gtfs.zip"
```

Sem esses arquivos, ou se a linha não estiver no GTFS, o trajeto liga as
paradas em linha reta. A propriedade `source` do trajeto diz qual foi usado
(`gtfs` ou `stops`).

Sem `stop_times.txt` e `stops.txt`, ou se a linha não estiver neles, as
paradas vêm da API Olho Vivo. Ela devolve só parte das paradas (às vezes uma
ou nenhuma) e em ordem de código, não do trajeto, então os índices dos trechos
ficam errados. O campo `stops_source` do `fetch_route` e do `locate_section`
diz de onde vieram (`gtfs` ou `sptrans`).
