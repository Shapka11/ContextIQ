"""Fine-tune sparse embeddings on technical complaints; keep unrelated tokens frozen."""
import hashlib
from pathlib import Path
import torch
from ml.review_network import ReviewNetwork
from ml.review_fragments import fragments

def train(source, target):
    torch.manual_seed(42)
    torch.set_num_threads(2)
    net = ReviewNetwork(source)
    failures = ['зависает','виснет','вылетает','тормозит','глючит','не запускается',
                'не работает','не открывается','зависло','не загружается','выдаёт ошибку']
    severe = ['невозможно пользоваться','пользоваться нельзя','невозможно работать',
              'работать невозможно','ничего не работает','невозможно войти']
    rows = []
    for issue in failures:
        for subject in ['сайт','всё','приложение','игра','после установки программа','экран','после обновления приложение','после перезапуска всё','после обновления сайт']:
            rows.append((subject+' '+issue,0))
            rows.append((subject+' постоянно '+issue,1))
            for tail in severe:
                rows.append((subject+' '+issue+', '+tail,1))
        rows.extend([('я спокоен, хотя сайт '+issue,2),
                     ('я доволен покупкой, но приложение '+issue,3)])
        for prefix in ['теперь больше не ','перестало ','уже не ','больше не ']:
            if not issue.startswith('не '):
                rows.append((prefix+issue+', я доволен',3))
        for subject in ['сайт','сервис','игра','программа','телефон','приложение']:
            rows.append((subject+' '+issue,0))
    rows.extend((s,1) for s in severe)
    # Only update fragment embeddings associated with malfunction vocabulary.
    anchor = set(fragments(' '.join(failures+severe)).tolist())
    anchor -= set(fragments('не всё ничего работать пользоваться войти нельзя выдаёт').tolist())
    anchor -= set(fragments('после обновления отлично всё хорошо рад покупке нравится спокойно доволен сайт программа приложение телефон работает открывается запускается загружается деньги спасибо').tolist())
    texts = [t for t,_ in rows]
    pieces = [fragments(t) for t in texts]
    model = net.fragments
    for p in model.head.parameters():
        p.requires_grad_(False)
    initial = model.lookup.weight
    with torch.no_grad():
        baseline = model(pieces).detach()
    mask = torch.zeros(len(initial),dtype=torch.bool)
    mask[list(anchor)] = True
    opt = torch.optim.SparseAdam(model.lookup.parameters(),lr=.005)
    for _ in range(65):
        logits = model(pieces)
        labels = torch.tensor([[0.,0.,float(y==3),float(y==2),float(y==1)] for _,y in rows])
        loss = torch.nn.functional.binary_cross_entropy_with_logits(logits[:,[0,1,2,4,11]],labels)
        other = [3,5,6,7,8,9,10,*range(12,24)]
        loss += .004*(logits[:,other]-baseline[:,other]).square().mean()
        opt.zero_grad()
        loss.backward()
        grad = model.lookup.weight.grad.coalesce()
        grad.values()[~mask[grad.indices()[0]]] = 0
        model.lookup.weight.grad = grad
        opt.step()
    state = torch.load(source,map_location='cpu',weights_only=True)
    state['failure_embeddings'] = (mask.nonzero().flatten(), model.lookup.weight.detach()[mask])
    state['version'] = 'reviews-spectrum-'+hashlib.sha256(model.lookup.weight.detach().numpy().tobytes()).hexdigest()[:12]
    torch.save(state,target)

if __name__ == '__main__':
    target = Path('.local/failures.pt')
    target.parent.mkdir(exist_ok=True)
    train(Path('models/review-neural.pt'), target)
